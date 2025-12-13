PicoProject

Firmware + server project for a Raspberry Pi Pico/Pico W setup.

Project Structure
picoproject/
├─ firmware/
│  ├─ build/                # CMake/Ninja build output (generated)
│  └─ ...                   # Pico SDK firmware source
├─ server/
│  ├─ server.py             # Python server
│  └─ ...                   # server files (routes, assets, etc.)
└─ README.md

Prerequisites (Windows)
Firmware side

Raspberry Pi Pico SDK installed and configured

CMake

Ninja

ARM GCC toolchain (e.g., arm-none-eabi-gcc)

USB drivers (usually automatic on Windows)

Server side

Python 3.x (you’re using Anaconda’s Python: C:\ProgramData\anaconda3\python.exe)

Recommended: a virtual environment (optional, but cleaner)

Environment Notes (Windows)

Some build tools can depend on cmd.exe and a proper System32 path. If you run into shell/tool issues, you can set:

set COMSPEC=C:\Windows\System32\cmd.exe
set PATH=C:\Windows\System32;%PATH%


Tip: Run those in the same terminal session where you build/run.

Build Firmware (Ninja)

From your project build directory:

cd "C:\Users\IT STORE\Desktop\picoproject\firmware\build"
ninja

Output

After building, you should get a firmware file in the build folder (commonly one of these):

*.uf2 (easy drag-and-drop flashing)

*.elf / *.bin (for debugging/programming tools)

Flash Firmware to Pico (UF2 method)

Unplug the Pico.

Hold BOOTSEL and plug it in via USB.

A drive (like RPI-RP2) will appear.

Copy the generated .uf2 file into that drive.

Pico will reboot automatically.

If you don’t see a .uf2, make sure your firmware CMake config is set to generate it.

Run the Server
cd "C:\Users\IT STORE\Desktop\picoproject\server"
"C:\ProgramData\anaconda3\python.exe" server.py

Dependencies

If server.py imports external libraries (Flask, FastAPI, websockets, serial, etc.), install them like:

"C:\ProgramData\anaconda3\python.exe" -m pip install -r requirements.txt


If you don’t have requirements.txt yet, create one later (recommended).

Typical Workflow

Build firmware:

cd "C:\Users\IT STORE\Desktop\picoproject\firmware\build"
ninja


Flash .uf2 to Pico.

Run server:

cd "C:\Users\IT STORE\Desktop\picoproject\server"
"C:\ProgramData\anaconda3\python.exe" server.py

Troubleshooting
ninja: command not found

Install Ninja and ensure it’s on PATH, or use the full path to ninja.exe.

arm-none-eabi-gcc not found / link errors

ARM toolchain not installed or not in PATH.

Pico not detected / no RPI-RP2 drive

Try another cable (some cables are power-only).

Try another USB port.

Hold BOOTSEL before plugging in.

Python server fails with ModuleNotFoundError

Install missing packages:

"C:\ProgramData\anaconda3\python.exe" -m pip install <package-name>


Or create requirements.txt and install from it.

Nice-to-have (recommended for GitHub)

Add these files:

.gitignore (ignore firmware/build/, __pycache__/, .env, etc.)

requirements.txt for server dependencies

A short “Configuration” section if you use ports, COM devices, or environment variables

License

Add your license here (MIT / Apache-2.0 / etc.).
