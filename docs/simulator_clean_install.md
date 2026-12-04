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

`"connected":true` means the simulator is ready, **even if the start script printed "Startup failed"**.

## If something goes wrong

| Message | Cause | Fix |
|---|---|---|
| `fatal: destination path '…/FEDT-Bigrid-UAS' already exists` | the old folder is still there | do steps 1–3 first |
| `Unsupported arguments: webots` or `unrecognized arguments: webots` | you are in the chair's newer version, not our copy | `git -C ~/FEDT-Bigrid-UAS log --oneline -1` must show our copy's latest commit; otherwise repeat steps 1–4 |
| Build stops at `COPY … UPSTREAM.md` or `compat/bridge.py` | you cloned the chair's repository instead of our copy | repeat steps 1–4 with our copy |
| `Permission denied: … .runtime/launcher.json` | `.runtime` was created by Docker as `root` | `sudo rm -rf …/simulation.ds-crazyflies/.runtime && mkdir …/simulation.ds-crazyflies/.runtime`, then start again |
| `Startup failed` but `curl` shows `"connected":true` | false alarm of the start script | nothing to do |
| `Startup failed` and `curl` shows nothing | Webots closed | read `simulation/ds-crazyflies-ext/simulation.ds-crazyflies/.runtime/webots.log`; if the display is the cause, run `wsl --shutdown` in Windows PowerShell and start again |
