// C++ backend of mip.reader: parse a fixed-width PDS3 ASCII table.
//
// It applies the checks and conversions of the Python backend (mip/reader.py)
// in the same order, and words its errors the same way, so the two backends
// are interchangeable. tests/test_fastreader.py compares them on the fixtures
// and on thousands of random fields.
//
// Python reads the file and passes its bytes (any contiguous buffer: bytes,
// memoryview, mmap), so this file does no I/O. Result: a dict with one NumPy
// array per numeric or time column and one list of str per text column, in
// label order.

#include <pybind11/numpy.h>
#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include <locale.h>  // newlocale, strtod_l (POSIX)

#include <charconv>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <limits>
#include <stdexcept>
#include <string>
#include <string_view>
#include <tuple>
#include <unordered_map>
#include <utility>
#include <vector>

namespace py = pybind11;

namespace {

// A table that does not match its label. Becomes mip._fastreader.TableError
// in Python, which mip.reader turns into ReaderError.
class TableError : public std::runtime_error {
    using std::runtime_error::runtime_error;
};

// --- Whitespace, as Python sees it --------------------------------------------

// float() and int() skip space and \t \n \v \f \r around a number.
bool is_number_space(char c) { return c == ' ' || (c >= '\t' && c <= '\r'); }

// str.strip() also removes the ASCII separators 0x1C to 0x1F.
bool is_text_space(char c) { return is_number_space(c) || (c >= '\x1c' && c <= '\x1f'); }

template <typename IsSpace>
std::string_view strip(std::string_view s, IsSpace is_space) {
    while (!s.empty() && is_space(s.front())) s.remove_prefix(1);
    while (!s.empty() && is_space(s.back())) s.remove_suffix(1);
    return s;
}

// --- Numbers --------------------------------------------------------------------

// ASCII_REAL, accepted exactly as Python's float() accepts it, except that
// underscores ("1_000") are refused, as in mip/reader.py.
bool parse_real(std::string_view field, double& out) {
    std::string_view s = strip(field, is_number_space);
    bool negative = false;
    if (!s.empty() && (s.front() == '+' || s.front() == '-')) {
        negative = s.front() == '-';
        s.remove_prefix(1);  // from_chars does not accept '+', so we take the sign
    }
    if (s.empty() || s.front() == '+' || s.front() == '-') return false;  // "+-5"
    // from_chars also reads C's "nan(chars)"; float() does not.
    if (s.find('(') != std::string_view::npos) return false;

    const char* end = s.data() + s.size();
    double value = 0.0;
    const auto [ptr, ec] = std::from_chars(s.data(), end, value);
    if (ptr != end) return false;  // not a number, or something after it
    if (ec == std::errc::result_out_of_range) {
        // Too large or too small for a double: float() gives inf or 0.0 there,
        // and so does strtod. The C locale makes '.' the decimal point.
        static const locale_t c_locale = newlocale(LC_ALL_MASK, "C", nullptr);
        const std::string copy(s);  // strtod needs a NUL-terminated string
        value = strtod_l(copy.c_str(), nullptr, c_locale);
    } else if (ec != std::errc()) {
        return false;
    }
    out = negative ? -value : value;
    return true;
}

// ASCII_INTEGER, accepted as Python's int() accepts it, limited to int64 and
// without underscores, as in mip/reader.py.
bool parse_integer(std::string_view field, std::int64_t& out) {
    std::string_view s = strip(field, is_number_space);
    if (!s.empty() && s.front() == '+') {
        s.remove_prefix(1);  // from_chars reads '-' itself, but not '+'
        if (!s.empty() && s.front() == '-') return false;  // "+-5"
    }
    const char* end = s.data() + s.size();
    std::int64_t value = 0;
    const auto [ptr, ec] = std::from_chars(s.data(), end, value);
    if (ec != std::errc() || ptr != end) return false;  // also refuses overflow
    out = value;
    return true;
}

// --- Times ----------------------------------------------------------------------

// Reads n digits starting at s[pos].
bool read_digits(std::string_view s, std::size_t pos, std::size_t n, int& value) {
    value = 0;
    for (std::size_t i = pos; i < pos + n; ++i) {
        if (s[i] < '0' || s[i] > '9') return false;
        value = value * 10 + (s[i] - '0');
    }
    return true;
}

bool is_leap_year(int y) { return (y % 4 == 0 && y % 100 != 0) || y % 400 == 0; }

int days_in_month(int y, int m) {
    static const int days[] = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
    return m == 2 && is_leap_year(y) ? 29 : days[m - 1];
}

// Days from 1970-01-01 to y-m-d in the Gregorian calendar, for y >= 1.
// Howard Hinnant's days_from_civil, the algorithm behind std::chrono's dates:
// count in 400-year eras starting on 1 March, so the leap day ends the year.
std::int64_t days_from_civil(int y, int m, int d) {
    y -= m <= 2 ? 1 : 0;
    const int era = y / 400;
    const int year_of_era = y - era * 400;                                  // [0, 399]
    const int day_of_year = (153 * (m > 2 ? m - 3 : m + 9) + 2) / 5 + d - 1;  // [0, 365]
    const int day_of_era =
        year_of_era * 365 + year_of_era / 4 - year_of_era / 100 + day_of_year;
    return std::int64_t{era} * 146097 + day_of_era - 719468;
}

// TIME as mip/reader.py accepts it: YYYY-MM-DDThh:mm:ss.f, every part at full
// width, 1 to 6 fraction digits, a real calendar date. Result in microseconds
// since 1970-01-01T00:00:00 UTC.
bool parse_time(std::string_view field, std::int64_t& out) {
    const std::string_view s = strip(field, is_text_space);
    if (s.size() < 21 || s.size() > 26) return false;
    const std::size_t n_fraction = s.size() - 20;
    int year = 0, month = 0, day = 0, hour = 0, minute = 0, second = 0, fraction = 0;
    const bool shape_ok =
        read_digits(s, 0, 4, year) && s[4] == '-' && read_digits(s, 5, 2, month) &&
        s[7] == '-' && read_digits(s, 8, 2, day) && s[10] == 'T' &&
        read_digits(s, 11, 2, hour) && s[13] == ':' && read_digits(s, 14, 2, minute) &&
        s[16] == ':' && read_digits(s, 17, 2, second) && s[19] == '.' &&
        read_digits(s, 20, n_fraction, fraction);
    if (!shape_ok) return false;
    if (year < 1 || month < 1 || month > 12 || day < 1 ||
        day > days_in_month(year, month) || hour > 23 || minute > 59 || second > 59) {
        return false;
    }
    for (std::size_t i = n_fraction; i < 6; ++i) fraction *= 10;  // ".3" = 300000 us
    const std::int64_t seconds =
        days_from_civil(year, month, day) * 86400 + hour * 3600 + minute * 60 + second;
    out = seconds * 1000000 + fraction;
    return true;
}

// --- Error messages -------------------------------------------------------------

// The field as Python's repr() shows it, so both backends print the same
// message. Only ASCII reaches here: the table is checked first.
std::string python_repr(std::string_view s) {
    const bool has_single = s.find('\'') != std::string_view::npos;
    const bool has_double = s.find('"') != std::string_view::npos;
    const char quote = has_single && !has_double ? '"' : '\'';
    const char* hex = "0123456789abcdef";
    std::string out(1, quote);
    for (const char c : s) {
        if (c == quote || c == '\\') {
            out += '\\';
            out += c;
        } else if (c == '\t') {
            out += "\\t";
        } else if (c == '\n') {
            out += "\\n";
        } else if (c == '\r') {
            out += "\\r";
        } else if (c < ' ' || c == '\x7f') {
            out += "\\x";
            out += hex[(c >> 4) & 0xF];
            out += hex[c & 0xF];
        } else {
            out += c;
        }
    }
    out += quote;
    return out;
}

// --- The table ------------------------------------------------------------------

enum class Kind { Real, Integer, Time, Text };

struct Column {
    std::string name;
    std::string data_type;  // as in the label, for error messages
    Kind kind = Kind::Text;
    std::size_t offset = 0;  // 0-based position in the row: START_BYTE - 1
    std::size_t bytes = 0;

    // Where the values go. Numeric and time columns write straight into the
    // NumPy array returned to Python; text columns keep views into the table.
    py::array array;
    double* reals = nullptr;
    std::int64_t* integers = nullptr;  // ASCII_INTEGER, and TIME in microseconds
    std::vector<std::string_view> texts;
};

using ColumnSpec = std::tuple<std::string, std::string, std::size_t, std::size_t>;

// Checks the column list and allocates the output arrays (needs the GIL).
// A bad spec is a programming error, not a bad file: mip.reader has already
// checked the label, so this raises ValueError, not TableError.
std::vector<Column> make_columns(const std::vector<ColumnSpec>& specs, std::size_t rows,
                                 std::size_t row_bytes) {
    std::vector<Column> columns;
    for (const auto& [name, data_type, start_byte, bytes] : specs) {
        if (start_byte < 1 || start_byte - 1 + bytes > row_bytes) {
            throw std::invalid_argument("column " + name + " does not fit in a row");
        }
        Column col;
        col.name = name;
        col.data_type = data_type;
        col.offset = start_byte - 1;
        col.bytes = bytes;
        const auto n = static_cast<py::ssize_t>(rows);
        if (data_type == "ASCII_REAL") {
            col.kind = Kind::Real;
            py::array_t<double> array(n);
            col.reals = array.mutable_data();
            col.array = array;
        } else if (data_type == "ASCII_INTEGER" || data_type == "TIME") {
            col.kind = data_type == "TIME" ? Kind::Time : Kind::Integer;
            py::array_t<std::int64_t> array(n);
            col.integers = array.mutable_data();
            col.array = array;
        } else if (data_type == "CHARACTER") {
            col.texts.reserve(rows);
        } else {
            throw std::invalid_argument("column " + name + ": unsupported DATA_TYPE " +
                                        data_type);
        }
        columns.push_back(std::move(col));
    }
    return columns;
}

// Same checks, same order, same messages as _check_layout in mip/reader.py.
void check_layout(std::string_view table, std::size_t rows, std::size_t row_bytes,
                  const std::string& file) {
    if (row_bytes != 0 && rows > std::numeric_limits<std::size_t>::max() / row_bytes) {
        throw std::invalid_argument("rows x row_bytes does not fit in memory");
    }
    const std::size_t expected = rows * row_bytes;
    if (table.size() != expected) {
        throw TableError(file + ": table is " + std::to_string(table.size()) +
                         " bytes, label announces " + std::to_string(rows) + " rows x " +
                         std::to_string(row_bytes) + " bytes = " + std::to_string(expected));
    }
    for (std::size_t r = 0; r < rows; ++r) {
        const std::size_t end = (r + 1) * row_bytes;
        if (row_bytes < 2 || table.substr(end - 2, 2) != "\r\n") {
            throw TableError(file + ": row " + std::to_string(r + 1) +
                             " does not end with CR LF");
        }
    }
    for (std::size_t i = 0; i < table.size(); ++i) {
        if (static_cast<unsigned char>(table[i]) >= 0x80) {
            throw TableError(file + ": row " + std::to_string(i / row_bytes + 1) +
                             " contains a non-ASCII byte");
        }
    }
}

// Converts every field, row by row and column by column, like the Python loop.
// Runs without the GIL: it touches only C++ memory and the NumPy buffers,
// which Python cannot see yet.
void parse_rows(std::string_view table, std::size_t rows, std::size_t row_bytes,
                std::vector<Column>& columns, const std::string& file) {
    for (std::size_t r = 0; r < rows; ++r) {
        const std::string_view row = table.substr(r * row_bytes, row_bytes);
        for (Column& col : columns) {
            const std::string_view field = row.substr(col.offset, col.bytes);
            bool ok = true;
            switch (col.kind) {
                case Kind::Real:
                    ok = parse_real(field, col.reals[r]);
                    break;
                case Kind::Integer:
                    ok = parse_integer(field, col.integers[r]);
                    break;
                case Kind::Time:
                    ok = parse_time(field, col.integers[r]);
                    break;
                case Kind::Text:
                    col.texts.push_back(strip(field, is_text_space));
                    break;
            }
            if (!ok) {
                throw TableError(file + ", row " + std::to_string(r + 1) + ", column " +
                                 col.name + ": cannot read " + python_repr(field) +
                                 " as " + col.data_type);
            }
        }
    }
}

py::dict parse_table(const py::buffer& data, std::size_t rows, std::size_t row_bytes,
                     const std::vector<ColumnSpec>& specs, const std::string& file) {
    // A view of the caller's bytes: no copy. The buffer_info keeps the object
    // alive and bytes cannot change, so it is safe to read without the GIL.
    const py::buffer_info info = data.request();
    if (info.ndim != 1 || info.itemsize != 1 || info.strides[0] != 1) {
        throw std::invalid_argument("data must be a contiguous buffer of bytes");
    }
    const std::string_view table(static_cast<const char*>(info.ptr),
                                 static_cast<std::size_t>(info.size));

    std::vector<Column> columns = make_columns(specs, rows, row_bytes);
    {
        py::gil_scoped_release release;  // other Python threads can run meanwhile
        check_layout(table, rows, row_bytes, file);
        parse_rows(table, rows, row_bytes, columns, file);
    }  // GIL taken back here, also when an exception leaves the block

    py::dict result;
    for (Column& col : columns) {
        if (col.kind == Kind::Text) {
            // Text columns hold few distinct values (modes, rates), so one
            // Python string is made per distinct value and shared by its rows,
            // instead of one per row (measured: the largest cost of this file).
            std::unordered_map<std::string_view, py::str> distinct;
            py::list texts(rows);
            for (std::size_t r = 0; r < rows; ++r) {
                const std::string_view text = col.texts[r];
                auto it = distinct.find(text);
                if (it == distinct.end()) {
                    it = distinct.emplace(text, py::str(text.data(), text.size())).first;
                }
                texts[r] = it->second;
            }
            result[py::str(col.name)] = texts;
        } else {
            result[py::str(col.name)] = col.array;
        }
    }
    return result;
}

}  // namespace

PYBIND11_MODULE(_fastreader, m) {
    m.doc() = "C++ backend of mip.reader: parse a fixed-width PDS3 ASCII table.";
    py::register_exception<TableError>(m, "TableError");
    m.def("parse_table", &parse_table, py::arg("data"), py::arg("rows"),
          py::arg("row_bytes"), py::arg("columns"), py::arg("file"),
          "Check and convert a table.\n\n"
          "data: the table's bytes; rows, row_bytes: from the label; columns: list of\n"
          "(NAME, DATA_TYPE, START_BYTE, BYTES); file: name used in error messages.\n"
          "Returns {NAME: values}: float64 (ASCII_REAL), int64 (ASCII_INTEGER),\n"
          "int64 microseconds since 1970 UTC (TIME), list of str (CHARACTER).\n"
          "Raises TableError when the table does not match its label.");
}
