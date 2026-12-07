cmake_minimum_required(VERSION 3.20)
project(HydraDrivers VERSION 1.0.0 LANGUAGES C CXX)

set(CMAKE_C_STANDARD 11)
set(CMAKE_CXX_STANDARD 17)

# Shared IOCTL ABI header library (available to user-mode and kernel-mode targets)
add_library(hydra_ioctl_abi INTERFACE)
target_include_directories(hydra_ioctl_abi INTERFACE
    "${CMAKE_CURRENT_SOURCE_DIR}/common"
)

# Optional FindWDK integration when building via CMake + WDK
if(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/cmake/FindWDK.cmake")
    list(APPEND CMAKE_MODULE_PATH "${CMAKE_CURRENT_SOURCE_DIR}/cmake")
    find_package(WDK QUIET)
endif()

add_subdirectory(hydra_input_filter)
add_subdirectory(hydra_vdisplay)
add_subdirectory(hydra_net_wfp)
