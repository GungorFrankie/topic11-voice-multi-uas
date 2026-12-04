# Clean (re)install of the simulator

Use this page when an older or different copy of the simulator is already on the computer, for example a clone of
the chair's repository [FEDT-Bigrid-UAS](https://github.com/ShaneCan/FEDT-Bigrid-UAS), and you want to switch to our
tested copy [FEDT-Bigrid-UAS-topic11](https://github.com/GungorFrankie/FEDT-Bigrid-UAS-topic11). For a first
installation on a new computer, follow step 4 of [SETUP.md](../SETUP.md) instead.

**Why our copy:** it is the chair's version `0b01ccd` (10 Nov 2026, tag `topic11-base`) plus the files that version
needs but that are not in the chair's repository (`UPSTREAM.md`, `src/wall_following/`, `wall_port` in
`config.json`, an empty `.runtime` folder) and a WSL display mount. The chair's newer version (from 17 Nov 2026) does
not build on a fresh clone, because its `compat/` folder is missing.

All commands run in Ubuntu (WSL). Docker must be running.

## 1 · Check that the old folder holds nothing of your own

Deleting cannot be undone, so look first:

```bash
cd ~/FEDT-Bigrid-UAS && git status --short; cd ~
```

- **No output:** only original files, safe to delete.
- **Lines appear:** these are files you changed or added. Copy what you want to keep somewhere else first, or move
  the whole folder aside instead of deleting it: `mv ~/FEDT-Bigrid-UAS ~/FEDT-Bigrid-UAS-old`.

## 2 · Stop the old simulator container

```bash
docker stop fedt-crazyflies-dev 2>/dev/null
docker rm fedt-crazyflies-dev 2>/dev/null
```

No output means nothing was running, which is fine.

## 3 · Delete the old folder

```bash
cd ~
sudo rm -rf ~/FEDT-Bigrid-UAS
ls ~
```

`sudo` is needed because Docker created some folders inside it as `root`. `ls ~` should no longer list
`FEDT-Bigrid-UAS`.

## 4 · Clone our copy, build and start

```bash
git clone https://github.com/GungorFrankie/FEDT-Bigrid-UAS-topic11.git ~/FEDT-Bigrid-UAS
cd ~/FEDT-Bigrid-UAS/cps.asset.crazyflie
bash controller/cf.PyControl/bin/start_dssim_docker.sh webots --action build   # 20-40 min the first time
bash controller/cf.PyControl/bin/start_dssim_docker.sh webots                  # start
```

## 5 · Check

In a second Ubuntu terminal:

```bash
curl -s http://127.0.0.1:5000/status | head -c 120; echo
```

`"connected":true` means the simulator is ready. The start terminal prints `READY — cf231, …, cf238` and stays open;
**Ctrl+C** there stops the simulator.

## Updating our copy

When the copy gets a fix (for example the launcher fix of 5 Dec 2026), update instead of reinstalling:

```bash
docker stop fedt-crazyflies-dev 2>/dev/null        # or Ctrl+C in the simulator terminal
cd ~/FEDT-Bigrid-UAS
git pull
git log --oneline -1                                # shows the newest commit of the copy
cd cps.asset.crazyflie
bash controller/cf.PyControl/bin/start_dssim_docker.sh webots
```

- **No new build** is needed when only the start script (`controller/cf.PyControl/bin/`) changed. When files that go
  into the image changed (`config.json`, other files under `controller/`, the `Dockerfile`), run
  `start_dssim_docker.sh webots --action build` once before starting; it is quick because most steps are cached.
- `git pull` refuses with "Your local changes … would be overwritten": you changed a file in the simulator folder.
  `git status --short` shows which. If you do not need the change: `git stash`, then `git pull` again.

### Changes in our copy

| Commit | Change |
|---|---|
| `0b01ccd` (tag `topic11-base`) | the chair's original version, 10 Nov 2026 |
| `2b777f9` | WSL display mount; optional WSL GPU example |
| `2be7e12` | `UPSTREAM.md`, needed by the Dockerfile |
| `72f7ea0` | empty `.runtime` folder, so the start script can write to it |
| `8b6e5ff` | `src/wall_following/` and `wall_port`, needed by the start services |
| `495b6e0` | start script watches the right container: no more false "Startup failed", READY is shown, Ctrl+C stops the simulator |

## If something goes wrong

| Message | Cause | Fix |
|---|---|---|
| `fatal: destination path '…/FEDT-Bigrid-UAS' already exists` | the old folder is still there | do steps 1–3 first |
| `Unsupported arguments: webots` or `unrecognized arguments: webots` | you are in the chair's newer version, not our copy | `git -C ~/FEDT-Bigrid-UAS log --oneline -1` must show our copy's latest commit; otherwise repeat steps 1–4 |
| Build stops at `COPY … UPSTREAM.md` or `compat/bridge.py` | you cloned the chair's repository instead of our copy | repeat steps 1–4 with our copy |
| `Permission denied: … .runtime/launcher.json` | `.runtime` was created by Docker as `root` | `sudo rm -rf …/simulation.ds-crazyflies/.runtime && mkdir …/simulation.ds-crazyflies/.runtime`, then start again |
| `Startup failed` but `curl` shows `"connected":true` | older clone, before the launcher fix | update the copy (section above) |
| `Startup failed` and `curl` shows nothing | Webots closed | read `simulation/ds-crazyflies-ext/simulation.ds-crazyflies/.runtime/webots.log`; if the display is the cause, run `wsl --shutdown` in Windows PowerShell and start again |
