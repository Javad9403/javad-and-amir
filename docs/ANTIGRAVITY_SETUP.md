# Antigravity AI Workspace Setup

Each collaborator runs their own local Google Antigravity (`agy`) installation, account, and sessions.

## Prerequisites
- Install Antigravity CLI (`agy`). Verified locally with **`agy v1.6.4`**.
- Confirm `--hub` support:
  ```bash
  agy --version
  agy --help | grep hub
  ```

## Optional Embedded WebView (Debian 12 GNOME)
The app works immediately using external browser/terminal hand-off. For native embedded WebView + VTE terminal inside **AI Workspace**:
```bash
sudo apt install gir1.2-webkit-6.0 gir1.2-vte-3.91
```

## Security & Collaboration Model
- One user's local Antigravity session is **never** automatically exposed to the other user.
- Permission gates remain enabled (the app never passes `--dangerously-skip-permissions`).
- Review agent changes in the **GitHub** tab before committing or pushing.
