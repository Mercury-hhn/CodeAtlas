use getrandom::getrandom;
use url::Url;

pub const MAX_EXPORT_BYTES: usize = 50 * 1024 * 1024;
const MAX_URI_BYTES: usize = 2048;

pub fn generate_auth_token() -> Result<String, String> {
    let mut bytes = [0u8; 32];
    getrandom(&mut bytes).map_err(|e| format!("生成本地鉴权令牌失败: {e}"))?;
    let mut hex = String::with_capacity(64);
    for b in bytes {
        use std::fmt::Write;
        let _ = write!(&mut hex, "{b:02x}");
    }
    Ok(hex)
}

fn contains_control_chars(s: &str) -> bool {
    s.chars().any(|c| c.is_control())
}

fn has_shell_meta(s: &str) -> bool {
    s.chars()
        .any(|c| matches!(c, '"' | '\'' | ';' | '|' | '&' | '$' | '<' | '>' | '?' | '*'))
}

fn percent_decode_basic(input: &str) -> String {
    let bytes = input.as_bytes();
    let mut out = Vec::with_capacity(bytes.len());
    let mut i = 0;
    while i < bytes.len() {
        if bytes[i] == b'%' && i + 2 < bytes.len() {
            let hi = (bytes[i + 1] as char).to_digit(16);
            let lo = (bytes[i + 2] as char).to_digit(16);
            if let (Some(h), Some(l)) = (hi, lo) {
                out.push(((h << 4) | l) as u8);
                i += 3;
                continue;
            }
        }
        out.push(bytes[i]);
        i += 1;
    }
    String::from_utf8_lossy(&out).into_owned()
}

fn is_valid_windows_drive_path(path: &str) -> bool {
    let p = path.strip_prefix('/').unwrap_or(path);
    let b = p.as_bytes();
    b.len() >= 3 && b[0].is_ascii_alphabetic() && b[1] == b':' && b[2] == b'/'
}

pub fn validate_external_uri(raw: &str) -> Result<String, String> {
    let trimmed = raw.trim();
    if trimmed.is_empty() {
        return Err("外部链接为空".to_string());
    }
    if trimmed.len() > MAX_URI_BYTES {
        return Err("外部链接长度超出安全限制".to_string());
    }
    if contains_control_chars(trimmed) {
        return Err("外部链接包含非法控制字符".to_string());
    }

    let parsed = Url::parse(trimmed).map_err(|_| "外部链接格式无效".to_string())?;
    let scheme = parsed.scheme();

    match scheme {
        "https" => {
            if parsed.host_str().is_none() {
                return Err("HTTPS 链接缺少合法主机名".to_string());
            }
            if !parsed.username().is_empty() || parsed.password().is_some() {
                return Err("HTTPS 链接不允许包含内嵌凭据".to_string());
            }
            Ok(parsed.to_string())
        }
        "cursor" | "vscode" => {
            if parsed.host_str() != Some("file") {
                return Err(format!("仅允许 {scheme}://file/ 本地文件跳转协议"));
            }
            if !parsed.username().is_empty() || parsed.password().is_some() {
                return Err("IDE 跳转链接不允许包含内嵌凭据".to_string());
            }

            // Validate the raw, unnormalized path BEFORE Url::parse dot-segment collapsing.
            let prefix = format!("{scheme}://file");
            if let Some(after_host) = trimmed.strip_prefix(&prefix) {
                let raw_path = after_host
                    .split(|c| c == '?' || c == '#')
                    .next()
                    .unwrap_or("");
                let raw_decoded = percent_decode_basic(raw_path);
                if contains_control_chars(&raw_decoded) || has_shell_meta(&raw_decoded) {
                    return Err("IDE 跳转路径包含非法字符".to_string());
                }
                if raw_decoded.contains('\\') || raw_decoded.starts_with("//") {
                    return Err("出于安全限制，不允许通过 UNC 路径跳转".to_string());
                }
                if raw_decoded
                    .split('/')
                    .any(|seg| seg == ".." || seg.contains('\0'))
                {
                    return Err("IDE 跳转路径不允许包含目录穿越片段".to_string());
                }
            }

            let decoded_path = percent_decode_basic(parsed.path());
            if contains_control_chars(&decoded_path) || has_shell_meta(&decoded_path) {
                return Err("IDE 跳转路径包含非法字符".to_string());
            }
            if decoded_path.contains('\\') || decoded_path.starts_with("//") {
                return Err("出于安全限制，不允许通过 UNC 路径跳转".to_string());
            }
            if decoded_path
                .split('/')
                .any(|seg| seg == ".." || seg.contains('\0'))
            {
                return Err("IDE 跳转路径不允许包含目录穿越片段".to_string());
            }
            #[cfg(windows)]
            if !is_valid_windows_drive_path(&decoded_path) {
                return Err("IDE 跳转路径必须是有效的本地盘符路径".to_string());
            }
            let _ = is_valid_windows_drive_path;
            Ok(trimmed.to_string())
        }
        _ => Err(format!("不支持的外部协议：{scheme}")),
    }
}

pub fn sanitize_html_filename(raw: &str) -> String {
    let base = raw
        .rsplit(|c| c == '/' || c == '\\')
        .next()
        .unwrap_or("")
        .replace("..", "");

    let cleaned: String = base
        .chars()
        .filter(|c| !c.is_control() && !matches!(c, '<' | '>' | ':' | '"' | '/' | '\\' | '|' | '?' | '*'))
        .collect();

    let trimmed = cleaned.trim().trim_matches('.');
    if trimmed.is_empty() {
        return "codeatlas-report.html".to_string();
    }
    if trimmed.to_ascii_lowercase().ends_with(".html") {
        trimmed.to_string()
    } else {
        format!("{trimmed}.html")
    }
}

pub fn open_shell_target(target: &str) -> Result<(), String> {
    #[cfg(windows)]
    {
        use std::ffi::OsStr;
        use std::os::windows::ffi::OsStrExt;
        use windows_sys::Win32::UI::Shell::ShellExecuteW;

        let op: Vec<u16> = OsStr::new("open").encode_wide().chain(Some(0)).collect();
        let file: Vec<u16> = OsStr::new(target).encode_wide().chain(Some(0)).collect();
        let result = unsafe {
            ShellExecuteW(
                std::ptr::null_mut(),
                op.as_ptr(),
                file.as_ptr(),
                std::ptr::null(),
                std::ptr::null(),
                1, // SW_SHOWNORMAL
            )
        };
        if (result as isize) <= 32 {
            return Err(format!("系统无法打开目标（错误码 {}）", result as isize));
        }
        Ok(())
    }
    #[cfg(not(windows))]
    {
        let _ = target;
        Err("当前平台暂未实现原生 ShellExecuteW".to_string())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn generates_64_char_unique_hex_tokens() {
        let a = generate_auth_token().unwrap();
        let b = generate_auth_token().unwrap();
        assert_eq!(a.len(), 64);
        assert_eq!(b.len(), 64);
        assert_ne!(a, b);
        assert!(a.chars().all(|c| c.is_ascii_hexdigit() && !c.is_ascii_uppercase()));
    }

    #[test]
    fn validates_allowed_uris() {
        assert!(validate_external_uri("https://github.com/Mercury-hhn/CodeAtlas").is_ok());
        assert!(validate_external_uri("cursor://file/D:/projects/demo/main.py:12").is_ok());
        assert!(validate_external_uri("vscode://file/C:/src/App.tsx:45").is_ok());
    }

    #[test]
    fn blocks_unsafe_uris() {
        assert!(validate_external_uri("javascript:alert(1)").is_err());
        assert!(validate_external_uri("file:///C:/Windows/System32/cmd.exe").is_err());
        assert!(validate_external_uri("https://user:pass@example.com").is_err());
        assert!(validate_external_uri("cursor://evil/D:/a.py:1").is_err());
        assert!(validate_external_uri("cursor://file//server/share/a.py:1").is_err());
        assert!(validate_external_uri("vscode://file/C:/src/../secret.txt:1").is_err());
        assert!(validate_external_uri("cursor://file/C:/src/a.py&calc.exe:1").is_err());
        assert!(validate_external_uri("cursor://file/C:/src/a.py\"|whoami:1").is_err());
    }

    #[test]
    fn sanitizes_html_filenames() {
        assert_eq!(sanitize_html_filename("../../evil/report.html"), "report.html");
        assert_eq!(sanitize_html_filename("my-atlas"), "my-atlas.html");
        assert_eq!(sanitize_html_filename("C:\\temp\\a:b*?.html"), "ab.html");
        assert_eq!(sanitize_html_filename("   "), "codeatlas-report.html");
    }

    #[test]
    fn rotates_log_file_over_limit() {
        let tmp = std::env::temp_dir().join(format!("codeatlas-log-test-{}", generate_auth_token().unwrap()));
        std::fs::create_dir_all(&tmp).unwrap();
        let log_path = tmp.join("engine.log");
        let prev_path = tmp.join("engine.log.prev");
        std::fs::write(&log_path, vec![b'x'; 64]).unwrap();

        crate::sidecar::rotate_log_if_needed(&log_path, 32).unwrap();
        assert!(!log_path.exists());
        assert!(prev_path.exists());
        assert_eq!(std::fs::metadata(&prev_path).unwrap().len(), 64);

        let _ = std::fs::remove_dir_all(&tmp);
    }
}
