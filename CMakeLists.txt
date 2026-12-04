cmake_minimum_required(VERSION 3.16)
project(clio LANGUAGES CXX)

add_library(clio src/learning.cpp)
target_include_directories(clio PUBLIC include)
target_compile_features(clio PUBLIC cxx_std_17)

include(CTest)
if(BUILD_TESTING)
    add_executable(learning_tests tests/learning_tests.cpp)
    target_link_libraries(learning_tests PRIVATE clio)
    add_test(NAME learning_tests COMMAND learning_tests)
endif()
