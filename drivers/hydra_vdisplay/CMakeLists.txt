cmake_minimum_required(VERSION 3.20)
project(hydra_vdisplay LANGUAGES CXX)

set(HYDRA_VDISP_SOURCES
    driver.cpp
    adapter.cpp
    monitor.cpp
    edid.cpp
    swapchain.cpp
    control.cpp
)

set(HYDRA_VDISP_HEADERS
    hydra_vdisplay.h
    ../common/hydra_ioctl.h
)

if(DEFINED WDK_FOUND AND WDK_FOUND)
    add_library(hydra_vdisplay SHARED
        ${HYDRA_VDISP_SOURCES}
        ${HYDRA_VDISP_HEADERS}
        hydra_vdisplay.rc
    )
    target_compile_features(hydra_vdisplay PRIVATE cxx_std_17)
    target_include_directories(hydra_vdisplay PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/../common")
    target_compile_definitions(hydra_vdisplay PRIVATE UNICODE _UNICODE IDDCX_VERSION_MAJOR=1 IDDCX_VERSION_MINOR=4)
    target_link_libraries(hydra_vdisplay PRIVATE IddCxStub d3d11 dxgi avrt)
else()
    add_custom_target(hydra_vdisplay_sources
        SOURCES
            ${HYDRA_VDISP_SOURCES}
            ${HYDRA_VDISP_HEADERS}
            hydra_vdisplay.inf
            hydra_vdisplay.rc
            hydra_vdisplay.vcxproj
    )
    message(STATUS "hydra_vdisplay: WDK/UMDF not active in CMake; use MSBuild with HydraDrivers.sln or drivers/scripts/build-drivers.ps1")
endif()
