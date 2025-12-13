

# PicoProject

Firmware + server project for a Raspberry Pi Pico/Pico W setup.

## Project Structure

```text
picoproject/
├─ firmware/
│  ├─ build/                # CMake/Ninja build output (generated)
│  └─ ...                   # Pico SDK firmware source
├─ server/
│  ├─ server.py             # Python server
│  └─ ...                   # server files (routes, assets, etc.)
└─ README.md
```

## Prerequisites (Windows)

### Firmware side

* **Raspberry Pi Pico SDK** installed and configured
* **CMake**
* **Ninja**
* **ARM GCC toolchain** (e.g., `arm-none-eabi-gcc`)
* **USB drivers** (usually automatic on Windows)

### Server side

* **Python 3.x** (you’re using Anaconda’s Python: `C:\ProgramData\anaconda3\python.exe`)
* Recommended: a virtual environment (optional, but cleaner)

## Environment Notes (Windows)

Some build tools can depend on `cmd.exe` and a proper System32 path. If you run into shell/tool issues, you can set:

```bat
set COMSPEC=C:\Windows\System32\cmd.exe
set PATH=C:\Windows\System32;%PATH%
```

> Tip: Run those in the **same terminal session** where you build/run.

## Build Firmware (Ninja)

From your project build directory:

```bat
cd "C:\Users\IT STORE\Desktop\picoproject\firmware\build"
ninja
```

### Output

After building, you should get a firmware file in the build folder (commonly one of these):

* `*.uf2` (easy drag-and-drop flashing)
* `*.elf` / `*.bin` (for debugging/programming tools)

## Flash Firmware to Pico (UF2 method)

1. Unplug the Pico.
2. Hold **BOOTSEL** and plug it in via USB.
3. A drive (like `RPI-RP2`) will appear.
4. Copy the generated `.uf2` file into that drive.
5. Pico will reboot automatically.

> If you don’t see a `.uf2`, make sure your firmware CMake config is set to generate it.

## Run the Server

```bat
cd "C:\Users\IT STORE\Desktop\picoproject\server"
"C:\ProgramData\anaconda3\python.exe" server.py
```

### Dependencies

If `server.py` imports external libraries (Flask, FastAPI, websockets, serial, etc.), install them like:

```bat
"C:\ProgramData\anaconda3\python.exe" -m pip install -r requirements.txt
```

If you don’t have `requirements.txt` yet, create one later (recommended).

## Typical Workflow

1. Build firmware:

   ```bat
   cd "C:\Users\IT STORE\Desktop\picoproject\firmware\build"
   ninja
   ```
2. Flash `.uf2` to Pico.
3. Run server:

   ```bat
   cd "C:\Users\IT STORE\Desktop\picoproject\server"
   "C:\ProgramData\anaconda3\python.exe" server.py
   ```




