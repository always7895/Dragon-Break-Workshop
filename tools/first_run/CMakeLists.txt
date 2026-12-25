cmake_minimum_required(VERSION 3.24)
project(ModOpsFirstRun VERSION 1.0.0 LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 23)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>DLL")
set(CMAKE_RUNTIME_OUTPUT_DIRECTORY "${CMAKE_SOURCE_DIR}/dist")
if(NOT MSVC OR NOT CMAKE_CXX_COMPILER_VERSION VERSION_EQUAL "19.44.35228.0")
    message(FATAL_ERROR "Requires pinned MSVC 19.44.35228.0")
endif()
foreach(pair IN ITEMS
        "${CMAKE_SOURCE_DIR}=Q:/modops/first_run"
        "${CMAKE_BINARY_DIR}=Q:/modops/build"
        "${MODOPS_REPRO_ROOT}=Q:/modops/deps")
    add_compile_options("/pathmap:${pair}")
endforeach()
if(NOT DEFINED MODOPS_COMMONLIB_SOURCE OR
   NOT EXISTS "${MODOPS_COMMONLIB_SOURCE}/CMakeLists.txt")
    message(FATAL_ERROR "Missing pinned CommonLib source")
endif()
if(NOT DEFINED COMMONLIB_PREBUILT_DIR OR
   NOT EXISTS "${COMMONLIB_PREBUILT_DIR}/lib/CommonLibSSE.lib")
    message(FATAL_ERROR "Missing pinned CommonLib prebuilt")
endif()
set(BUILD_TESTS OFF CACHE BOOL "" FORCE)
set(SKSE_SUPPORT_PATCH_SAFETY OFF CACHE BOOL "" FORCE)
set(ENABLE_SKYRIM_SE ON CACHE BOOL "" FORCE)
set(ENABLE_SKYRIM_AE ON CACHE BOOL "" FORCE)
set(ENABLE_SKYRIM_VR OFF CACHE BOOL "" FORCE)
add_subdirectory("${MODOPS_COMMONLIB_SOURCE}" "${CMAKE_BINARY_DIR}/commonlib" EXCLUDE_FROM_ALL)
include("${MODOPS_COMMONLIB_SOURCE}/cmake/CommonLibSSE.cmake")
add_commonlibsse_plugin(
    ModOpsFirstRun
    NAME "ModOpsFirstRun"
    AUTHOR "Dragon Break Workshop"
    VERSION "1.0.0"
    USE_ADDRESS_LIBRARY
    SOURCES ModOpsFirstRun.cpp
)
target_precompile_headers(ModOpsFirstRun PRIVATE
    "${CMAKE_CURRENT_SOURCE_DIR}/../qa_coc/PCH.h")
target_compile_definitions(ModOpsFirstRun PRIVATE WIN32_LEAN_AND_MEAN NOMINMAX)
target_compile_options(ModOpsFirstRun PRIVATE /W3 /EHsc /Zc:preprocessor)
