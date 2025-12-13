# PicoProject

Firmware and server project built around the **Raspberry Pi Pico / Pico W**.  
The project uses the **Pico SDK** for embedded firmware development and a **Python server** for communication and control.

---

## Project Structure

```text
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

