## PicoProject

*Firmware and server project built around the Raspberry Pi Pico / Pico W.*
This project uses the Raspberry Pi Pico SDK for firmware development and a Python-based server for communication and control.
----

###Project Structure
picoproject/
├─ firmware/
│  ├─ build/                 # Generated build files (CMake + Ninja)
│  └─ src/                   # Pico SDK firmware source code
│
├─ server/
│  ├─ server.py              # Python server application
│  └─ ...                    # Additional server files
│
└─ README.md
---

###Prerequisites
-**Firmware (Windows)**

-**Raspberry Pi Pico SDK**

-**CMake**

-**Ninja**

-**ARM GCC Toolchain (arm-none-eabi-gcc)**

USB cable with data support

Server

Python 3.x

Anaconda Python distribution

The Python executable used in this project is located at:

C:\ProgramData\anaconda3\python.exe

Environment Setup (Windows)

If you encounter issues related to the shell or build tools, ensure that the Windows command interpreter and system path are properly set.
Run the following commands in the same terminal session before building or running the project:

set COMSPEC=C:\Windows\System32\cmd.exe
set PATH=C:\Windows\System32;%PATH%

Building the Firmware

Navigate to the firmware build directory and compile the project using Ninja:

cd "C:\Users\IT STORE\Desktop\picoproject\firmware\build"
ninja


After a successful build, firmware output files will be generated inside the build directory.

Firmware Output

The build process typically produces one or more of the following files:

.uf2 file for easy flashing to the Pico

.elf or .bin files for debugging or advanced flashing

Flashing the Firmware to Raspberry Pi Pico

Disconnect the Raspberry Pi Pico from USB.

Press and hold the BOOTSEL button.

While holding BOOTSEL, connect the Pico to the computer via USB.

A removable drive named RPI-RP2 will appear.

Copy the generated .uf2 firmware file into this drive.

The Pico will automatically reboot and run the firmware.

Running the Server

Open a new terminal window and navigate to the server directory:

cd "C:\Users\IT STORE\Desktop\picoproject\server"


Run the server using the Anaconda Python executable:

"C:\ProgramData\anaconda3\python.exe" server.py

Python Dependencies

If the server depends on external Python libraries, install them using pip:

"C:\ProgramData\anaconda3\python.exe" -m pip install -r requirements.txt


If requirements.txt does not exist yet, it is recommended to create one listing all required dependencies.

Typical Workflow

Build the firmware using Ninja.

Flash the generated .uf2 file to the Raspberry Pi Pico.

Start the Python server.

Verify communication between the Pico and the server.
