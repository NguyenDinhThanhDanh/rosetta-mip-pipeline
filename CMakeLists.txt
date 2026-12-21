# Builds the optional C++ reader, mip._fastreader (src/fastreader.cpp).
# Driven by scikit-build-core: `pip install -e .` runs CMake and installs the
# module into the mip package.

cmake_minimum_required(VERSION 3.15...3.31)
project(${SKBUILD_PROJECT_NAME} LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)  # -std=c++17, not -std=gnu++17

find_package(Python REQUIRED COMPONENTS Interpreter Development.Module)
find_package(pybind11 CONFIG REQUIRED)

pybind11_add_module(_fastreader src/fastreader.cpp)
# Any warning is an error. -O2 comes after CMake's own optimisation flag, so
# it is the one used.
target_compile_options(_fastreader PRIVATE -O2 -Wall -Wextra -Werror)

# Debug build for CI: AddressSanitizer catches out-of-bounds reads and
# use-after-free, UndefinedBehaviorSanitizer catches overflow and similar.
# -fno-sanitize-recover makes undefined behaviour stop the tests.
option(MIP_SANITIZE "Build with AddressSanitizer and UndefinedBehaviorSanitizer" OFF)
if(MIP_SANITIZE)
  set(SANITIZE_FLAGS -fsanitize=address,undefined -fno-sanitize-recover=undefined)
  target_compile_options(_fastreader PRIVATE ${SANITIZE_FLAGS} -O1 -g -fno-omit-frame-pointer)
  target_link_options(_fastreader PRIVATE ${SANITIZE_FLAGS})
endif()

install(TARGETS _fastreader LIBRARY DESTINATION mip)
