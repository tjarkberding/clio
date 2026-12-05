cmake_minimum_required(VERSION 3.18)
project(Clio LANGUAGES CXX)

option(CLIO_BUILD_PUSH_TO_TALK "Build Linux GPIO and realtime voice support" OFF)

include(FetchContent)
find_package(Threads REQUIRED)
find_package(nlohmann_json 3.9 QUIET)
if(NOT TARGET nlohmann_json::nlohmann_json)
  set(JSON_BuildTests OFF CACHE BOOL "" FORCE)
  FetchContent_Declare(nlohmann_json
    GIT_REPOSITORY https://github.com/nlohmann/json.git
    GIT_TAG v3.11.3
    GIT_SHALLOW TRUE)
  FetchContent_MakeAvailable(nlohmann_json)
endif()

find_package(httplib CONFIG QUIET)
if(NOT TARGET httplib::httplib)
  find_package(PkgConfig QUIET)
  if(PkgConfig_FOUND)
    pkg_check_modules(HTTPLIB QUIET IMPORTED_TARGET cpp-httplib)
  endif()
  if(NOT TARGET PkgConfig::HTTPLIB)
    set(HTTPLIB_USE_OPENSSL_IF_AVAILABLE OFF CACHE BOOL "" FORCE)
    set(HTTPLIB_USE_ZLIB_IF_AVAILABLE OFF CACHE BOOL "" FORCE)
    set(HTTPLIB_USE_BROTLI_IF_AVAILABLE OFF CACHE BOOL "" FORCE)
    FetchContent_Declare(httplib
      GIT_REPOSITORY https://github.com/yhirose/cpp-httplib.git
      GIT_TAG v0.18.6
      GIT_SHALLOW TRUE)
    FetchContent_MakeAvailable(httplib)
  endif()
endif()

add_executable(clio src/main.cpp src/dashboard.cpp src/voice_playback.cpp)
target_compile_features(clio PRIVATE cxx_std_17)
target_link_libraries(clio PRIVATE nlohmann_json::nlohmann_json Threads::Threads)
if(TARGET PkgConfig::HTTPLIB)
  target_link_libraries(clio PRIVATE PkgConfig::HTTPLIB)
else()
  target_link_libraries(clio PRIVATE httplib::httplib)
endif()

if(CLIO_BUILD_PUSH_TO_TALK)
  if(NOT CMAKE_SYSTEM_NAME STREQUAL "Linux")
    message(FATAL_ERROR "Clio push-to-talk requires Linux GPIO and ALSA support")
  endif()
  find_package(CURL 7.86 REQUIRED)
  find_package(PkgConfig REQUIRED)
  pkg_check_modules(GPIOD REQUIRED IMPORTED_TARGET libgpiod>=2.0)
  target_sources(clio PRIVATE src/push_to_talk.cpp src/push_to_talk_input.cpp src/realtime_voice.cpp)
  target_compile_definitions(clio PRIVATE CLIO_PUSH_TO_TALK=1)
  target_link_libraries(clio PRIVATE CURL::libcurl PkgConfig::GPIOD)
endif()
