# Open Maestro on an iPhone

This option uses Tailscale for the phone-to-console connection. The console remains a Maestro peer and connects to the hub using the native transport. The iPhone uses Safari and shares that console's identity. It does not become a worker or enroll as a separate machine.

## First installation on an Ubuntu AI box

Use a separate checkout for the preview. The installer leaves the classic workspace, agents and services alone. Existing projects from the classic workspace will not appear in this preview.

Connect the AI box and the phone to your tailnet. From the regular Linux account on the AI box, run the following once.

```sh
git clone --single-branch --branch feature/maestro-network https://github.com/jmiedreich-ux/Maestro.git ~/Maestro-Phone
cd ~/Maestro-Phone/workforce
bash network/setup-phone.sh
```

The script checks for a conflicting Tailscale route, installs missing Ubuntu build prerequisites with your approval, builds the peer library in the checkout, and tests the phone access checks. It creates a systemd user service called `maestro-preview`. Keep this checkout in place. Use a strong Maestro password. When prompted for your Tailscale login, enter the account name shown in Tailscale on the phone, usually an email address. Do not enter your Tailscale password.

The script uses [Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve) on HTTPS port 8443. Follow any HTTPS authorization link from Tailscale. If the script reports that lingering is disabled, run `sudo loginctl enable-linger "$(id -un)"` to keep your user services running after logout. This setting applies to the whole Linux user account.

Open the **Open in Safari** address on your phone and sign in to Maestro. For a shortcut, use **Share → Add to Home Screen**. The desktop bookmark stays at http://127.0.0.1:8787/ on the AI box. No SSH tunnel is needed for the phone.

## Existing paired console

If you already run a paired network console, use its Python environment in workforce. Run `python -m network.phone --node` and restart that console. For an existing local preview omit `--node`. If you used a custom home, pass the same `--home` path. Check `tailscale serve status` and use the printed Serve command only if 8443 is free. The installer and this manual path are alternatives.

## Access and recovery

- Tailscale Serve must send the exact configured Tailscale user login. Devices signed in as that user can reach the sign-in page. Restrict network access further in your tailnet policy if needed. Tagged source devices lack a personal login. The separate phone session requires the Maestro password.
- Keep both browser listeners bound to loopback. Only the dedicated phone listener on 8788 should be behind Serve. Never use Funnel. Never publish the desktop, classic or worker ports. The identity check trusts the local host and Tailscale Serve. Use a trusted machine.
- A 403 response usually means the Tailscale login or host does not match. A waiting page means the Maestro peer is offline. Inspect `tailscale serve status` and `journalctl --user -u maestro-preview -n 30`. If only the Serve step was interrupted, check that the port is still free and run `sudo tailscale serve --bg --https=8443 http://127.0.0.1:8788`.
- To disable phone access run `network/.venv/bin/python -m network.phone --off` from workforce, adding `--node` if appropriate. Remove only the route created here with `sudo tailscale serve --https=8443 off`. To end every existing owner session use the hub's reset-owner command with its actual home, such as `network/.venv/bin/python -m network reset-owner --home ~/.maestro-network/preview/hub` for the preview.
- To stop the standalone preview run `systemctl --user disable --now maestro-preview`. This leaves its data on disk.
