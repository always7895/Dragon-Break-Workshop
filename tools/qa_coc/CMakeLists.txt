cmake_minimum_required(VERSION 3.24)

project(ModOpsQACoc VERSION 1.0.0 LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 23)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>DLL")
set(CMAKE_RUNTIME_OUTPUT_DIRECTORY "${CMAKE_SOURCE_DIR}/dist")

if(NOT MSVC OR NOT CMAKE_CXX_COMPILER_VERSION VERSION_EQUAL "19.44.35228.0")
    message(FATAL_ERROR "Reproduction requires MSVC 19.44.35228.0")
endif()
if(NOT DEFINED MODOPS_REPRO_ROOT)
    message(FATAL_ERROR "Pass -DMODOPS_REPRO_ROOT=<verified dependency cache>")
endif()
# Apply before adding CommonLib: its std::source_location strings also need
# stable names. Generated plugin/PCH source paths come from the binary tree.
foreach(pair IN ITEMS
        "${CMAKE_SOURCE_DIR}=Q:/modops/qa_coc"
        "${CMAKE_BINARY_DIR}=Q:/modops/build"
        "${MODOPS_REPRO_ROOT}=Q:/modops/deps")
    add_compile_options("/pathmap:${pair}")
endforeach()

if(NOT DEFINED MODOPS_COMMONLIB_SOURCE OR NOT EXISTS "${MODOPS_COMMONLIB_SOURCE}/CMakeLists.txt")
    message(FATAL_ERROR "Pass verified pinned -DMODOPS_COMMONLIB_SOURCE=<CommonLibSSE-NG v16.5.0>")
endif()
if(NOT DEFINED COMMONLIB_PREBUILT_DIR OR
   NOT EXISTS "${COMMONLIB_PREBUILT_DIR}/lib/CommonLibSSE.lib")
    message(FATAL_ERROR "Pass verified pinned -DCOMMONLIB_PREBUILT_DIR=<MSVC v16.5.0 bundle>")
endif()

set(BUILD_TESTS OFF CACHE BOOL "" FORCE)
set(SKSE_SUPPORT_PATCH_SAFETY OFF CACHE BOOL "" FORCE)
set(ENABLE_SKYRIM_SE ON CACHE BOOL "" FORCE)
set(ENABLE_SKYRIM_AE ON CACHE BOOL "" FORCE)
set(ENABLE_SKYRIM_VR OFF CACHE BOOL "" FORCE)
# The published bundle uses MSVC 19.51; VS 2022 uses 19.44. CommonLib's
# prebuilt resolver safely falls back to this pinned source build for ABI safety.

add_subdirectory("${MODOPS_COMMONLIB_SOURCE}" "${CMAKE_BINARY_DIR}/commonlib" EXCLUDE_FROM_ALL)
include("${MODOPS_COMMONLIB_SOURCE}/cmake/CommonLibSSE.cmake")
add_commonlibsse_plugin(
    ModOpsQACoc
    NAME "ModOpsQACoc"
    AUTHOR "Dragon Break Workshop (CocOnLoad upstream attribution in LICENSE)"
    VERSION "1.0.0"
    USE_ADDRESS_LIBRARY
    SOURCES ModOpsQACoc.cpp
)
target_precompile_headers(ModOpsQACoc PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/PCH.h")
target_compile_definitions(ModOpsQACoc PRIVATE WIN32_LEAN_AND_MEAN NOMINMAX)
target_compile_options(ModOpsQACoc PRIVATE /W3 /EHsc /Zc:preprocessor)
