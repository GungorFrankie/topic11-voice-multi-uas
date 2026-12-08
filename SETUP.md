# Setup guide: from a fresh computer to the desktop icon

This guide installs everything needed to run the project, step by step. Every step ends with a **check**, so
you know it worked before you go on. At any point you can run the automatic check:

```bash
bash scripts/check_setup.sh
```

It lists every part as `OK`, `MISSING` (with the command that fixes it) or `NOT NOW` (installed but not started).

| | |
|---|---|
| **Tested on** | Windows 11, WSL2 with Ubuntu 24.04, NVIDIA GTX 1650 Ti (4 GB) |
| **Also works on** | plain Ubuntu 22.04 / 24.04 (skip step 1) |
| **Time** | about 1–2 hours, mostly downloads (simulator image, language model) |
| **Disk space** | about 25 GB free |
| **You need** | an NVIDIA graphics card for the language model; everything else runs on the CPU |

> **Only want to look at the code?** Steps 6 and 8 alone are enough: the offline self-test and the test
> stand-ins in `tests/mocks/` run without simulator, GPU or language model.

---

## Step 1 · Ubuntu on Windows (WSL2)

Open **PowerShell as administrator** and run:

```powershell
wsl --install -d Ubuntu-24.04
```

Restart Windows when asked, open **Ubuntu** from the Start menu and choose a user name and password.
All further commands are typed into this Ubuntu window.

**Check:** `lsb_release -d` shows `Ubuntu 24.04`.

## Step 2 · Graphics driver

Install the current **NVIDIA driver on Windows** (from nvidia.com or the GeForce app). Do **not** install a
driver inside Ubuntu: WSL uses the Windows driver. Then restart WSL in PowerShell: `wsl --shutdown`.

**Check:** `nvidia-smi` in Ubuntu shows your graphics card and its memory.

## Step 3 · Docker (runs the simulator)

```bash
sudo apt update
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER
```

Close the Ubuntu window and open it again (so the group change takes effect).

**Check:** `docker run --rm hello-world` prints "Hello from Docker!".

## Step 4 · Simulator (Webots + ROS 2, eight Crazyflie drones)

The simulator comes from the chair's repository
[FEDT-Bigrid-UAS](https://github.com/ShaneCan/FEDT-Bigrid-UAS) (MIT license, Tianxiong Zhang). We use our pinned
copy [FEDT-Bigrid-UAS-topic11](https://github.com/GungorFrankie/FEDT-Bigrid-UAS-topic11): the chair's version
`0b01ccd` (10 Nov 2026, tag `topic11-base`) plus a WSL display mount and the files that version needs but that are
not in the chair's repository. The chair's repository has changed since then (see the note below), so use the copy
to get exactly the tested setup. **Another simulator folder already on the computer?** Follow
[docs/simulator_clean_install.md](docs/simulator_clean_install.md) first.

```bash
cd ~
git clone https://github.com/GungorFrankie/FEDT-Bigrid-UAS-topic11.git ~/FEDT-Bigrid-UAS
cd ~/FEDT-Bigrid-UAS/cps.asset.crazyflie
bash controller/cf.PyControl/bin/start_dssim_docker.sh webots --action build   # first time only, 20-40 min
bash controller/cf.PyControl/bin/start_dssim_docker.sh webots                  # start
```

> **Newer chair version (from 17 Nov 2026).** If you use the chair's current repository instead: leave out `webots`
> (the script adds it itself), build with `--action build` before the first start, and switch to the eight-drone
> world, whose positions match our `pipeline/world.json`:
> `cd simulation/ds-crazyflies-ext/simulation.ds-crazyflies && cp -n crazyflie.wbt crazyflie.original.wbt && cp crazyflie8.wbt crazyflie.wbt`.
> The default world there has 12 drones at other positions, and the flight scripts would refuse to fly.

A Webots window opens; after about a minute the terminal prints `READY — cf231, …, cf238` and stays open.
Leave this terminal open while you work and run everything else in a second terminal; **Ctrl+C** stops the
simulator. Already installed and want the latest fixes of our copy? See
[docs/simulator_clean_install.md](docs/simulator_clean_install.md#updating-our-copy).

**Check** (in a second Ubuntu window):

```bash
curl -s http://127.0.0.1:5000/status | head -c 120; echo
```

If this prints drone data with `"connected":true`, the simulator is ready. (Clones from before 5 Dec 2026 printed a
false "Startup failed" although the simulator was running; `git pull` in `~/FEDT-Bigrid-UAS` fixes it.)

## Step 5 · Local language model (Ollama + Qwen3 4B)

```bash
sudo apt install -y zstd
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen3:4b            # about 2.5 GB
```

Ollama usually starts by itself as a background service. If not, run `ollama serve` in its own terminal.

**Check:** `ollama run qwen3:4b "Say hello in one word."` answers within a minute or two (type `/bye` to leave).

## Step 6 · This repository and its Python packages

```bash
cd ~
git clone https://github.com/GungorFrankie/topic11-voice-multi-uas.git
cd ~/topic11-voice-multi-uas
sudo apt install -y python3-requests python3-jsonschema python3-matplotlib
```

**Check:** `python3 pipeline/check_missions.py` ends with `All examples behave as expected.`

## Step 7 · 4D path planner (4DPlanning, Task 5)

One script installs the libraries, downloads the planner and builds it (it also removes two leftover files from
the authors' computer that break the build on other machines):

```bash
bash ~/topic11-voice-multi-uas/scripts/install_4dplanning.sh               # builds into ~/4DPlanning
```

**Check:** the script ends with `OK: /home/<you>/4DPlanning/preflight_plan works`. Then run the full check:

```bash
bash scripts/check_setup.sh
```

All lines should be `OK`. `NOT NOW` for Ollama or the simulator only means it is not started at the moment;
`NOT NOW` for the desktop icon is fixed in step 9.

## Step 8 · First runs, from simple to complete

Run these from the `pipeline/` folder: `cd ~/topic11-voice-multi-uas/pipeline`

| # | What | Command | Needs |
|---|---|---|---|
| a | Mission examples against the schema | `python3 check_missions.py` | nothing |
| b | Validators on all examples | `python3 validators.py --examples` | nothing |
| c | 4D plan for two crossing drones | `python3 ../task5_compiler/planner4d.py ../task5_compiler/cross_test_mission.json --planner ~/4DPlanning/preflight_plan --plot` | step 7 |
| d | Fly a hand-written mission | `python3 fly_mission.py examples/valid/v2_two_deliveries_then.json` | simulator |
| e | LLM writes a mission (with correction loop) | `python3 generate_mission.py "Bring the blood sample to the hospital." --correct 3` | Ollama |
| f | **Whole chain**: request → LLM → validators → 4D compiler → flight | `python3 run_pipeline.py "Bring the blood sample to the lab and the medicine to the hospital at the same time." --fly` | everything |

A flight starts only if every drone is where the plan starts. Script (d) needs a restart of the simulator before
each flight. With (f) add `--return-home` (the drones fly back to their start after the mission) or `--from-sim`
(plan from where they are now) to fly again without a restart; the panel offers the same as *Start* and
*After the mission*.
The flight scripts refuse to fly otherwise.

### Without simulator and GPU: the test stand-ins

`tests/mocks/` contains small servers that imitate the simulator and Ollama, so the scripts can be tried on
any computer:

```bash
cd ~/topic11-voice-multi-uas
python3 tests/mocks/mock_ollama.py &          # imitates Ollama
python3 tests/mocks/mock_sim_fly.py 120 &     # imitates the eight drones (4x speed) for 120 s
cd pipeline
python3 run_pipeline.py "Bring the blood sample to the lab and the medicine to the hospital at the same time." --planner straight --fly
```

Stop the stand-ins afterwards (`pkill -f tests/mocks/`), and never run them while the real simulator or Ollama
is running: they use the same ports.

## Step 9 · Desktop icon (control panel)

The control panel does everything above from one window: start the simulator, plan and fly missions, run the
evaluation and read its reports. One command puts it on the desktop:

```bash
cd ~/topic11-voice-multi-uas
bash ui/install_desktop.sh
```

- **Windows (WSL):** creates **Topic 11 Mission Planner** on the Windows desktop and in the Start menu. A
  double-click starts the panel in Ubuntu (in the background, together with Ollama if needed) and opens it as a
  Chrome window. Without Chrome it opens in the default browser.
- **Linux:** creates the same entry in the applications menu and on the desktop.

**Check:** double-click the icon. After a few seconds the panel opens; the chips at the top show the simulator,
the scene, Ollama and 4DPlanning. Closing the window stops the panel a few seconds later (not while an evaluation, a flight or a simulator started from the panel is still running).
Run `bash ui/install_desktop.sh` again after moving or updating the repository. How to use the panel:
[ui/README.md](ui/README.md).

## Step 10 · Speech input (Whisper, Task 6)

Spoken requests are turned into text on this computer by Whisper (through `faster-whisper`). It is optional: everything
else works without it. Ubuntu 24.04 refuses a plain `pip install` ("externally-managed-environment"); with `--user
--break-system-packages` the package goes into your home folder (`~/.local`) only, and Ubuntu's own packages stay as
they are. The second line checks that.

```bash
sudo apt install -y python3-pip
python3 -m pip install --user --break-system-packages faster-whisper
python3 -c "import numpy, matplotlib, faster_whisper; print('ok')"
cd ~/topic11-voice-multi-uas
python3 pipeline/speech.py --download    # loads the "small" model once (about 0.5 GB)
```

Whisper runs on the CPU by default, so the graphics card stays free for the language model. With a graphics card
of 6 GB or more you can try `export TOPIC11_WHISPER_DEVICE=cuda` (and `TOPIC11_WHISPER_MODEL=medium` for better
accuracy) before starting the panel.

**Check:** the chip **Whisper small** at the top of the panel is green. On the Mission tab, click **Speak**, say
"Bring the blood sample to the hospital", click **Stop**: the text appears in the request box within a few
seconds. The first time, Chrome asks for the microphone: allow it. From a terminal: `python3 pipeline/speech.py
recording.wav` prints the text.

---

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `Startup failed: Simulator exited during startup` | (a) an older clone of our copy with the launcher bug, or (b) the WSL display stopped working | (a) update the copy (`git pull`, see [updating](docs/simulator_clean_install.md#updating-our-copy)); (b) in PowerShell `wsl --shutdown`, reopen Ubuntu, start again |
| `start_dssim_docker.sh: the following arguments are required: backend` | simulator name missing (pinned copy) | add `webots` to the command |
| `start_dssim_docker.sh: unrecognized arguments: webots` | you use the chair's newer version | leave out `webots` (see the note in step 4) |
| Flight refused: drones not at their start positions, 12 drones in Webots | the newer chair version loads its 12-drone world | copy `crazyflie8.wbt` over `crazyflie.wbt` (note in step 4) |
| Flight script: `NOT FLOWN: cf233 is at (…)` | drones still where the last flight ended | plan again with *Start: where the drones are now* (`--from-sim`), or restart the simulator; next time use *After the mission: back to start* (`--return-home`) |
| Script waits forever, positions frozen | simulation clock stopped (Webots paused or closed) | press play in Webots or restart the simulator |
| The language model needs minutes per request | part of the model runs on the CPU (`ollama ps` shows e.g. `18%/82% CPU/GPU`), slowed further by Webots' software rendering | close other programs that use the GPU; measure LLM times with the simulator closed |
| `Ollama is not running` | service not started | `ollama serve` in its own terminal |
| Ollama installer fails | `zstd` missing | `sudo apt install -y zstd` |
| 4DPlanning: `Could not find … boost_system` / `boost_filesystem` | Boost parts missing | `sudo apt install -y libboost-all-dev` (the install script does this) |
| 4DPlanning: `/home/amath/Documents/4DPlanning does not exist` | old build files from the authors' computer | delete `CMakeCache.txt CMakeFiles Makefile cmake_install.cmake` (the install script does this) |
| 4DPlanning: `libboost_program_options.so.1.74.0: cannot open` | you ran the authors' prebuilt binary | delete `preflight_plan` and build it again (the install script does this) |
| 4DPlanning seems stuck at `getInitialSolution() started` | the large demo map (400 × 400 × 25 cells) takes very long | use our hall-sized maps (`planner4d.py` writes them for you) |
| `No module named requests` / `jsonschema` / `matplotlib` | Python package missing | `sudo apt install -y python3-requests python3-jsonschema python3-matplotlib` |
| `apt` 404 errors | outdated package lists | `sudo apt update` first |
| Desktop icon: nothing happens for a while, then an error box | the panel did not start in Ubuntu | the box shows the end of `ui/logs/panel.log`; run `bash ui/start_panel.sh` in the repository to see the full error |
| Terminal: `Port 8600 is in use` | a panel is already running (e.g. started in a terminal) | use that one, or stop it (Quit button or Ctrl+C) and click the icon again |
| Desktop icon (Windows): no icon after `install_desktop.sh` | Windows interop switched off in WSL | `powershell.exe` must work in Ubuntu; see `/etc/wsl.conf` (`[interop] enabled=true`), then `wsl --shutdown` |
| Panel: "4DPlanning not found" | planner not built, or built elsewhere | step 7, or start the panel with `--planner /path/to/preflight_plan` |
| Docker: `permission denied … docker.sock` | your user is not in the docker group yet | `sudo usermod -aG docker $USER`, close and reopen Ubuntu |

Still stuck? Open an issue in the repository with the command you ran and the last 20 lines of its output.
