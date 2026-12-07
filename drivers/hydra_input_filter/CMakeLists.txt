cmake_minimum_required(VERSION 3.20)
project(hydra_input_filter LANGUAGES C)

set(HYDRA_INPUT_SOURCES
    driver.c
    filter.c
    routing.c
    control.c
)

set(HYDRA_INPUT_HEADERS
    hydra_input_filter.h
    ../common/hydra_ioctl.h
)

if(DEFINED WDK_FOUND AND WDK_FOUND)
    wdk_add_driver(hydra_input_filter
        KMDF 1.15
        ${HYDRA_INPUT_SOURCES}
        ${HYDRA_INPUT_HEADERS}
        hydra_input_filter.rc
    )
    target_include_directories(hydra_input_filter PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/../common")
    target_link_libraries(hydra_input_filter PRIVATE WDK::WDMSEC)
    target_compile_options(hydra_input_filter PRIVATE /W4 /WX /std:c11)
else()
    add_custom_target(hydra_input_filter_sources
        SOURCES
            ${HYDRA_INPUT_SOURCES}
            ${HYDRA_INPUT_HEADERS}
            hydra_input_filter.inf
            hydra_input_filter.rc
            hydra_input_filter.vcxproj
    )
    message(STATUS "hydra_input_filter: WDK not active in CMake; use MSBuild with HydraDrivers.sln or drivers/scripts/build-drivers.ps1")
endif()
