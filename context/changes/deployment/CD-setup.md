# CD setup: changing `scripts/vps_deploy.sh`

`scripts/vps_deploy.sh` is the only thing the CI key can run on the VPS. The VPS runs a
**root-owned copy** at `/usr/local/sbin/deploy-money-allocation`, not the repo file. A deploy
never updates that copy, so every change to the script in git needs a manual re-install.

First-time setup (key, `authorized_keys`, sudoers, host key) is in
[local-to-vps-deploy-instruction.md](local-to-vps-deploy-instruction.md#one-time-ci-access-setup).
This page covers only what to do after the script changes.

## Why the copy is manual

- `app` owns the git checkout, so running the repo file as root would let `app` change what root
  executes. The root-owned copy closes that.
- A merge to `main` deploys the new commit **using the old installed script**. A changed script
  takes effect from the **next** deploy after you install it.

## When a re-install is needed

| Change | Re-install script | Also do |
| --- | --- | --- |
| Any edit to `scripts/vps_deploy.sh` | yes | steps below |
| New binary the script calls (for example `curl`, `flock`) | yes | `apk add <pkg>` on the server first |
| New env var the app needs | no | add it to `/etc/money-allocation.env` by hand, then restart |
| New `mysqlclient` wheel | no | place it in `/opt/wheels/`; the script requires exactly one match |
| Changed install path or script name | yes | update `authorized_keys` and the sudoers rule to the new path |
| Changed argument contract (not a 40-hex SHA) | yes | update `.github/workflows/deploy.yml` and the `authorized_keys` forced command together |
| Workflow, docs or app code only | no | nothing |

## Procedure

Done by a human over `ssh frog@frog03.frogvps.dev -p 10541` then `sudo su`. Agents do not run it
(the `sudo` password is human-only).

1. **Merge the script change to `main` first.** The server rejects any SHA that is not an
   ancestor of `origin/main`, and the install below reads from `origin/main`.

2. **Fetch the new script without touching the checkout.** After an automated deploy the checkout
   is on a detached HEAD, so `git pull --ff-only` fails. Read the file from `origin/main`
   instead:

   ```sh
   su app -s /bin/sh -c 'cd /opt/money-allocation/src && git fetch --quiet origin && git show origin/main:scripts/vps_deploy.sh' > /tmp/vps_deploy.sh
   ```

3. **Review the diff before installing.** The script runs as root.

   ```sh
   diff /usr/local/sbin/deploy-money-allocation /tmp/vps_deploy.sh
   ```

4. **Check no deploy is running**, then replace the file atomically. `mv` swaps the inode, so a
   deploy already executing the old copy is not corrupted; an in-place overwrite would be.

   ```sh
   ls /run/money-allocation-deploy.lock && ps | grep '[d]eploy-money-allocation'   # expect no process
   install -o root -g root -m 0755 /tmp/vps_deploy.sh /usr/local/sbin/deploy-money-allocation.new
   mv /usr/local/sbin/deploy-money-allocation.new /usr/local/sbin/deploy-money-allocation
   rm /tmp/vps_deploy.sh
   ```

5. **Confirm the install.**

   ```sh
   ls -l /usr/local/sbin/deploy-money-allocation              # root root, -rwxr-xr-x
   /usr/local/sbin/deploy-money-allocation not-a-sha; echo $?  # prints usage, then 2
   ```

6. **Prove the restricted path from the laptop** with the CI key. `<sha>` is a commit already on
   `origin/main`:

   ```sh
   ssh -i ~/.ssh/money-allocation-ci -p 10541 frog@frog03.frogvps.dev <sha>    # deploys, exits 0
   ssh -i ~/.ssh/money-allocation-ci -p 10541 frog@frog03.frogvps.dev whoami   # refused, exit 2
   ```

   Then confirm `https://frog03-20541.wykr.es/healthz` returns 200.

## If the new script is wrong

The old copy is gone after step 4. Recover by checking out the previous version of the file in
git, then repeating steps 2 to 5 against that commit:

```sh
su app -s /bin/sh -c 'cd /opt/money-allocation/src && git show <good-sha>:scripts/vps_deploy.sh' > /tmp/vps_deploy.sh
```

Deploys with a broken script fail closed: the run goes red and the server stays on its previous
commit, unless the failure is after `migrate`. In that case, fix forward with a corrected script.

## Checklist for the script author

- `sh -n scripts/vps_deploy.sh` and `shellcheck scripts/vps_deploy.sh` are clean (CI runs ShellCheck).
- `sh scripts/vps_deploy.sh not-a-sha` and `sh scripts/vps_deploy.sh` both exit 2 before any side
  effect.
- The script stays POSIX `sh` (Alpine busybox): no bashisms.
- Validation of the SHA stays ahead of any `su -c` string that interpolates it.
- A PR that changes the script says in its description that the server copy needs a re-install.
