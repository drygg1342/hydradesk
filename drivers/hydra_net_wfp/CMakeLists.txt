cmake_minimum_required(VERSION 3.20)
project(hydra_net_wfp LANGUAGES C)

set(HYDRA_NET_SOURCES
    driver.c
    callout.c
    rules.c
    control.c
)

set(HYDRA_NET_HEADERS
    hydra_net_wfp.h
    ../common/hydra_ioctl.h
)

if(DEFINED WDK_FOUND AND WDK_FOUND)
    wdk_add_driver(hydra_net_wfp
        KMDF 1.15
        ${HYDRA_NET_SOURCES}
        ${HYDRA_NET_HEADERS}
        hydra_net_wfp.rc
    )
    target_include_directories(hydra_net_wfp PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/../common")
    target_compile_definitions(hydra_net_wfp PRIVATE NDIS_SUPPORT_NDIS6=1 NDIS630=1 POOL_NX_OPTIN=1)
    target_link_libraries(hydra_net_wfp PRIVATE WDK::FWPKCLNT WDK::UUID WDK::WDMSEC WDK::NETIO)
    target_compile_options(hydra_net_wfp PRIVATE /W4 /WX /std:c11)
else()
    add_custom_target(hydra_net_wfp_sources
        SOURCES
            ${HYDRA_NET_SOURCES}
            ${HYDRA_NET_HEADERS}
            hydra_net_wfp.inf
            hydra_net_wfp.rc
            hydra_net_wfp.vcxproj
    )
    message(STATUS "hydra_net_wfp: WDK not active in CMake; use MSBuild with HydraDrivers.sln or drivers/scripts/build-drivers.ps1")
endif()
