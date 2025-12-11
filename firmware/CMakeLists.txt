cmake_minimum_required(VERSION 3.13)

# Pull in the Pico SDK (this must come BEFORE project())
include(pico_sdk_import.cmake)

# Name of the project and languages
project(bio_lab_station C CXX ASM)

# C / C++ standards
set(CMAKE_C_STANDARD 11)
set(CMAKE_CXX_STANDARD 17)

# Initialize the Pico SDK
pico_sdk_init()

# Create the main executable from main.c
add_executable(main
    main.c
)

# 🔴 ADD THESE TWO LINES:
pico_enable_stdio_usb(main 1)
pico_enable_stdio_uart(main 0)

# Link the required libraries
target_link_libraries(main
    pico_stdlib
    hardware_adc
    hardware_pwm
    hardware_gpio
)

# Create UF2, bin, etc.
pico_add_extra_outputs(main)
