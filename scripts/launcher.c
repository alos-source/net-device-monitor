/* Tiny native Win32 launcher for Network Device Monitor portable ZIP.
 *
 * Lives in the root of the portable folder alongside README.md & LICENSE, and
 * launches .\app\DeviceMonitor.exe so all Nuitka .dll/.pyd runtime files stay
 * neatly tucked away inside .\app\.
 */

#define _CRT_SECURE_NO_WARNINGS
#define UNICODE
#define _UNICODE
#define WIN32_LEAN_AND_MEAN

#include <windows.h>
#include <wchar.h>

static int has_wait_flag(const wchar_t *cmdline) {
    if (!cmdline || !*cmdline) {
        return 0;
    }
    return wcsstr(cmdline, L"--print-build-info") != NULL;
}

int WINAPI wWinMain(
    HINSTANCE hInstance,
    HINSTANCE hPrevInstance,
    LPWSTR lpCmdLine,
    int nCmdShow
) {
    (void)hInstance;
    (void)hPrevInstance;

    wchar_t self_path[MAX_PATH * 4];
    DWORD len = GetModuleFileNameW(NULL, self_path, (DWORD)(sizeof(self_path) / sizeof(self_path[0])));
    if (len == 0 || len >= (sizeof(self_path) / sizeof(self_path[0]))) {
        MessageBoxW(
            NULL,
            L"Could not determine launcher path.",
            L"Network Device Monitor",
            MB_OK | MB_ICONERROR
        );
        return 1;
    }

    /* Strip filename to get root directory */
    wchar_t *last_sep = wcsrchr(self_path, L'\\');
    if (!last_sep) {
        last_sep = wcsrchr(self_path, L'/');
    }
    if (last_sep) {
        *(last_sep + 1) = L'\0';
    }

    /* Build target path: <root>\app\DeviceMonitor.exe */
    wchar_t target_exe[MAX_PATH * 4];
    _snwprintf(
        target_exe,
        sizeof(target_exe) / sizeof(target_exe[0]),
        L"%sapp\\DeviceMonitor.exe",
        self_path
    );
    target_exe[(sizeof(target_exe) / sizeof(target_exe[0])) - 1] = L'\0';

    /* Build full command line: "<target_exe>" <forwarded args> */
    wchar_t full_cmd[MAX_PATH * 8];
    if (lpCmdLine && *lpCmdLine) {
        _snwprintf(
            full_cmd,
            sizeof(full_cmd) / sizeof(full_cmd[0]),
            L"\"%s\" %s",
            target_exe,
            lpCmdLine
        );
    } else {
        _snwprintf(
            full_cmd,
            sizeof(full_cmd) / sizeof(full_cmd[0]),
            L"\"%s\"",
            target_exe
        );
    }
    full_cmd[(sizeof(full_cmd) / sizeof(full_cmd[0])) - 1] = L'\0';

    STARTUPINFOW si;
    PROCESS_INFORMATION pi;
    ZeroMemory(&si, sizeof(si));
    ZeroMemory(&pi, sizeof(pi));
    si.cb = sizeof(si);
    si.dwFlags = STARTF_USESHOWWINDOW;
    si.wShowWindow = (WORD)nCmdShow;

    int wait_child = has_wait_flag(lpCmdLine);
    BOOL ok = CreateProcessW(
        target_exe,
        full_cmd,
        NULL,
        NULL,
        wait_child ? TRUE : FALSE,
        0,
        NULL,
        NULL,
        &si,
        &pi
    );

    if (!ok) {
        wchar_t err_msg[MAX_PATH * 5];
        _snwprintf(
            err_msg,
            sizeof(err_msg) / sizeof(err_msg[0]),
            L"Failed to launch:\n%s\n\nPlease make sure the 'app' folder was extracted alongside DeviceMonitor.exe.",
            target_exe
        );
        err_msg[(sizeof(err_msg) / sizeof(err_msg[0])) - 1] = L'\0';
        MessageBoxW(NULL, err_msg, L"Network Device Monitor", MB_OK | MB_ICONERROR);
        return 1;
    }

    DWORD exit_code = 0;
    if (wait_child) {
        WaitForSingleObject(pi.hProcess, INFINITE);
        GetExitCodeProcess(pi.hProcess, &exit_code);
    }

    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return (int)exit_code;
}
