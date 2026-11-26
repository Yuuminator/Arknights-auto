// Arknights Auto Daily - desktop window.
// 1. Finds the project folder (the one with start-server.ps1) next to / above this exe.
// 2. Starts the local panel server (hidden) if it isn't running yet. It keeps running when
//    the window closes, so base auto-rotate and phone access keep working.
// 3. Shows a short "Starting..." splash, then the panel at http://localhost:<port>/.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::net::{SocketAddr, TcpStream};
use std::path::{Path, PathBuf};
use std::process::Command;
use std::time::Duration;
use tauri::{WebviewUrl, WebviewWindowBuilder};

fn project_root() -> Option<PathBuf> {
    let exe = std::env::current_exe().ok()?;
    let mut dir = exe.parent()?.to_path_buf();
    for _ in 0..6 {
        if dir.join("start-server.ps1").exists() {
            return Some(dir);
        }
        dir = dir.parent()?.to_path_buf();
    }
    None
}

fn panel_port(root: &Path) -> u16 {
    let text = std::fs::read_to_string(root.join("config").join("server.toml")).unwrap_or_default();
    for line in text.lines() {
        let l = line.trim();
        if let Some(rest) = l.strip_prefix("port") {
            let v: String = rest.trim_start_matches([' ', '=']).chars().take_while(|c| c.is_ascii_digit()).collect();
            if let Ok(p) = v.parse::<u16>() {
                return p;
            }
        }
    }
    8000
}

fn is_running(port: u16) -> bool {
    TcpStream::connect_timeout(&SocketAddr::from(([127, 0, 0, 1], port)), Duration::from_millis(300)).is_ok()
}

fn start_server(root: &Path) -> std::io::Result<()> {
    #[cfg(windows)]
    use std::os::windows::process::CommandExt;
    let mut cmd = Command::new("powershell");
    cmd.args(["-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-File"])
        .arg(root.join("start-server.ps1"))
        .current_dir(root);
    #[cfg(windows)]
    cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
    cmd.spawn().map(|_| ())
}

fn main() {
    tauri::Builder::default()
        .setup(|app| {
            let root = project_root();
            let port = root.as_deref().map(panel_port).unwrap_or(8000);
            let mut problem = String::new();
            match &root {
                None => problem = "This app has to be inside the Arknights Auto Daily folder (next to Start.bat).".into(),
                Some(r) if !is_running(port) => {
                    if !r.join(".venv").exists() {
                        problem = "Not installed yet: double-click Install.bat in the app folder first.".into();
                    } else if let Err(e) = start_server(r) {
                        problem = format!("Couldn't start the panel server: {e}");
                    }
                }
                _ => {}
            }
            let init = format!(
                "window.__AK_DESKTOP = {{ port: {port}, problem: {:?} }};",
                problem
            );
            WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
                .title("Arknights Auto Daily")
                .inner_size(1380.0, 880.0)
                .min_inner_size(900.0, 600.0)
                .center()
                .initialization_script(&init)
                .disable_drag_drop_handler() // let the page handle drag & drop itself
                .build()?;
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("error while running the app");
}
