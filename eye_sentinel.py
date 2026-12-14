import ctypes
import math
import os
import subprocess
import sys
import time


COLOR_CACHE = {}


def fg(r, g, b):
    r = 0 if r < 0 else (255 if r > 255 else int(r))
    g = 0 if g < 0 else (255 if g > 255 else int(g))
    b = 0 if b < 0 else (255 if b > 255 else int(b))
    key = (r, g, b)
    code = COLOR_CACHE.get(key)
    if code is None:
        code = f"\033[38;2;{r};{g};{b}m"
        COLOR_CACHE[key] = code
    return code


def clamp01(x):
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def lerp(a, b, t):
    return a + (b - a) * t


def setup_console(cols=None, lines=None, disable_quick_edit=True):
    if os.name != "nt":
        return
    try:
        kernel32 = ctypes.windll.kernel32
        if cols is not None and lines is not None:
            os.system(f"mode con: cols={cols} lines={lines} >nul 2>&1")
        os.system("chcp 65001 >nul 2>&1")

        out_h = kernel32.GetStdHandle(-11)
        out_mode = ctypes.c_ulong()
        if kernel32.GetConsoleMode(out_h, ctypes.byref(out_mode)):
            kernel32.SetConsoleMode(out_h, out_mode.value | 0x0004)

        if disable_quick_edit:
            in_h = kernel32.GetStdHandle(-10)
            in_mode = ctypes.c_ulong()
            if kernel32.GetConsoleMode(in_h, ctypes.byref(in_mode)):
                new_mode = (in_mode.value & ~0x0040) | 0x0080
                kernel32.SetConsoleMode(in_h, new_mode)
    except Exception:
        pass


def get_size(default_cols=132, default_lines=36):
    try:
        sz = os.get_terminal_size()
        return max(30, min(180, sz.columns)), max(12, min(60, sz.lines))
    except Exception:
        return default_cols, default_lines


def pack_row(items):
    out = []
    prev = None
    for col, ch in items:
        if col != prev:
            out.append("\033[0m" if col is None else col)
            prev = col
        out.append(ch)
    if prev is not None:
        out.append("\033[0m")
    return "".join(out)


def render_eye(width, height, openness, jitter, t, tension, glitch, stinger):
    cx = width * 0.5
    cy = height * 0.5
    rx = max(6.0, width * lerp(0.28, 0.33, clamp01(tension + stinger * 0.5)))
    ry = max(0.45, height * lerp(0.35, 0.42, clamp01(tension + stinger * 0.6)) * openness)

    snap = math.sin(t * lerp(6.0, 12.0, clamp01(tension + stinger))) * math.cos(t * 3.1)
    jerk = 2.6 if snap > 0.58 else (-2.5 if snap < -0.58 else math.sin(t * 2.3) * 1.0)
    gx_off = (
        jerk * openness
        + math.sin(t * lerp(40.0, 75.0, stinger))
        * lerp(0.25, 1.1, clamp01(tension * 0.6 + stinger))
        * jitter
    )
    gy_off = (
        math.cos(t * 4.5) * 0.85 * openness
        + math.cos(t * lerp(34.0, 65.0, stinger))
        * lerp(0.18, 0.7, clamp01(tension * 0.6 + stinger))
        * jitter
    )

    iris_rx = min(rx * 0.45, lerp(9.2, 10.4, stinger))
    iris_ry = min(max(2.0, height * 0.25), lerp(8.2, 9.2, stinger))
    pupil_r = (
        lerp(2.5, 1.35, clamp01(jitter * 0.65 + tension * 0.5))
        * lerp(1.0, 0.52, stinger)
        * clamp01(openness * 1.2)
    )

    eff_glitch = clamp01(glitch + stinger * 0.65)
    lines = []

    for y in range(height):
        dy = y - cy
        shift = 0
        if eff_glitch > 0.0:
            w = math.sin(y * 1.9 + t * lerp(55.0, 95.0, stinger))
            if abs(w) > lerp(0.55, 0.28, stinger):
                shift = int(w * lerp(4.0, 16.0, eff_glitch))

        row = []
        for x in range(width):
            sx = x + shift
            dx = (sx - cx) * 0.46
            eye_norm = math.sqrt((dx / rx) ** 2 + (dy / ry) ** 2)

            edge_x = rx / 0.46
            side_dist = max(0.0, abs(sx - cx) - edge_x * 0.90)
            side_env = math.exp(-side_dist * lerp(0.075, 0.032, clamp01(tension + stinger))) * math.exp(
                -(dy * dy) / lerp(85.0, 175.0, clamp01(tension + stinger))
            )
            side_wave = (
                math.sin(
                    side_dist * lerp(0.48, 0.75, stinger)
                    - t * lerp(10.0, 22.0, clamp01(tension + stinger))
                )
                * side_env
            )

            glitch_bar = (
                eff_glitch > 0.30
                and abs(dy) < height * 0.45
                and ((x + int(t * 105) + y * 13) % int(lerp(19, 9, stinger)) == 0)
                and math.sin(y * 3.1 + t * 29.0) > lerp(0.4, -0.2, stinger)
            )

            halo = (
                stinger > 0.25
                and openness > 0.15
                and abs(eye_norm - lerp(1.16, 1.08, stinger)) < 0.065
                and math.sin(math.atan2(dy, dx) * 18.0 + t * 25.0) > -0.25
            )

            if openness <= 0.05:
                lid_y = (dx / rx) ** 2 * 0.5
                if abs(dy - lid_y) < 0.75 and abs(dx) <= rx * 1.02:
                    tx = clamp01(1.0 - abs(dx) / (rx * 1.02))
                    row.append(
                        (
                            fg(lerp(90, 235, tx), lerp(6, 22, tx), lerp(6, 22, tx)),
                            "=" if tx > 0.35 else "-",
                        )
                    )
                else:
                    row.append((None, " "))
                continue

            if eye_norm <= 1.0:
                gx = dx - gx_off
                gy = dy - gy_off
                iris_d = math.sqrt((gx / iris_rx) ** 2 + (gy / iris_ry) ** 2)
                pupil_d = math.hypot(gx, gy)

                if eye_norm >= 0.91:
                    if dy < 0 and abs(dx) < rx * 0.90 and (sx % 4 == 0):
                        row.append((fg(255, 65, 35), "/"))
                    elif dy > 0 and abs(dx) < rx * 0.88 and ((sx + 2) % 5 == 0):
                        row.append((fg(195, 20, 18), "\\"))
                    else:
                        row.append((fg(245, 25, 18), "#"))

                elif pupil_d <= pupil_r:
                    glare_d = math.hypot(gx + pupil_r * 0.4, gy + pupil_r * 0.4)
                    if stinger > 0.55 and pupil_d <= max(0.55, pupil_r * 0.55):
                        row.append((fg(255, 45, 30), "!"))
                    elif glare_d <= max(0.65, pupil_r * 0.35):
                        row.append((fg(255, 150, 120), "*"))
                    elif pupil_d >= pupil_r * 0.78:
                        row.append((fg(240, 25, 20), "@"))
                    else:
                        row.append((fg(18, 2, 2), "#"))

                elif iris_d <= 1.0:
                    ang = math.atan2(gy, gx)
                    pa = t * lerp(4.5, 11.0, clamp01(tension + stinger))
                    pb = t * 4.5
                    fib = (
                        0.55 * math.sin(ang * 24.0 + pa)
                        + 0.30 * math.cos(ang * 13.0 - pb)
                        + 0.15 * math.sin(iris_d * 18.0)
                    )
                    sh = clamp01(0.55 + 0.45 * fib) * (1.0 - 0.18 * iris_d)
                    col = fg(
                        lerp(145, 255, sh),
                        lerp(4, lerp(34, 75, clamp01(tension + stinger)), sh ** 1.6),
                        lerp(4, 22, sh ** 1.8),
                    )
                    sym = (
                        "#"
                        if iris_d > 0.88
                        else ("@" if fib > 0.30 else ("%" if fib > -0.1 else "+"))
                    )
                    row.append((col, sym))

                else:
                    pv = t * 2.2
                    v1 = math.sin(gx * 0.55 + gy * 0.95 + math.sin(gy * 0.4) * 2.5)
                    v2 = math.cos(gx * 0.35 - gy * 1.10 + pv)
                    thr = lerp(0.962, 0.88, clamp01(tension + stinger * 0.8))
                    if (abs(v1) > thr or abs(v2) > 0.95) and abs(gx) > iris_rx * 0.65:
                        row.append((fg(255, 24, 18), "/"))
                    else:
                        sh = clamp01((eye_norm - 0.5) / 0.5)
                        col = fg(lerp(165, 95, sh), lerp(22, 10, sh), lerp(22, 10, sh))
                        row.append((col, ":" if (sx + y) % 4 == 0 else "."))
            else:
                if halo:
                    row.append((fg(255, 32, 22), "#"))
                elif abs(side_wave) > lerp(0.20, 0.10, clamp01(tension + stinger)):
                    s = clamp01(abs(side_wave) * lerp(1.45, 2.2, clamp01(tension + stinger)))
                    col = fg(
                        lerp(110, 255, s),
                        lerp(8, lerp(35, 65, stinger), s ** 1.5),
                        lerp(8, 22, s ** 1.7),
                    )
                    sym = (
                        "<"
                        if sx < cx
                        else ">"
                        if s > 0.72
                        else ("!" if s > 0.45 else ("~" if s > 0.28 else "-"))
                    )
                    row.append((col, sym))
                elif glitch_bar:
                    row.append((fg(210, 22, 18), "-"))
                else:
                    row.append((None, " "))

        lines.append(pack_row(row))

    return "\n".join(lines)


def open_in_terminal_window():
    """Открывает основное окно терминала (а не запускает в нижней панели VS Code)."""
    script_path = os.path.abspath(__file__)
    flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)

    if os.name == "nt":
        # Запуск через cmd.exe даёт иконку терминала и отдельное окно
        cmd = f'cmd.exe /c ""{sys.executable}" "{script_path}" --spawned"'
        subprocess.Popen(cmd, creationflags=flags)
        sys.exit(0)
    elif sys.platform == "darwin":
        apple_script = (
            f'tell application "Terminal" to do script '
            f'"\\"{sys.executable}\\" \\"{script_path}\\" --spawned; exit"'
        )
        subprocess.Popen(["osascript", "-e", apple_script])
        sys.exit(0)
    else:
        for term in (["gnome-terminal", "--"], ["xfce4-terminal", "-e"], ["xterm", "-e"]):
            try:
                subprocess.Popen(term + [sys.executable, script_path, "--spawned"])
                sys.exit(0)
            except FileNotFoundError:
                continue


def spawn_empty_terminals(count=10, hold_seconds=2.0):
    """Открывает 10 окон через оболочку терминала (с иконкой терминала) на 2 сек."""
    script_path = os.path.abspath(__file__)
    flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
    procs = []

    if os.name == "nt":
        for _ in range(count):
            # Вызываем через cmd.exe, чтобы окно принадлежало терминалу, а не python.exe
            cmd = f'cmd.exe /c ""{sys.executable}" "{script_path}" --empty-hold {hold_seconds}"'
            procs.append(subprocess.Popen(cmd, creationflags=flags))
            time.sleep(0.03)
    elif sys.platform == "darwin":
        for _ in range(count):
            cmd = f'"{sys.executable}" "{script_path}" --empty-hold {hold_seconds}; exit'
            procs.append(
                subprocess.Popen(
                    ["osascript", "-e", f'tell application "Terminal" to do script "{cmd}"']
                )
            )
            time.sleep(0.05)
    else:
        for term in (["gnome-terminal", "--"], ["xfce4-terminal", "-e"], ["xterm", "-e"]):
            try:
                for _ in range(count):
                    procs.append(
                        subprocess.Popen(
                            term + [sys.executable, script_path, "--empty-hold", str(hold_seconds)]
                        )
                    )
                    time.sleep(0.03)
                break
            except FileNotFoundError:
                continue

    time.sleep(hold_seconds)
    for p in procs:
        try:
            if p.poll() is None:
                p.terminate()
        except Exception:
            pass


def run_main(duration=10.0):
    setup_console(cols=132, lines=36, disable_quick_edit=True)
    sys.stdout.write("\033[2J\033[H\033[?25l")
    sys.stdout.flush()

    start = time.time()
    next_blink = start + 1.15
    blinking = False
    openness = 1.0
    step = 0.0

    try:
        while True:
            now = time.time()
            t = now - start
            if t >= duration:
                break

            tension = clamp01((t - 2.5) / max(1.0, duration - 4.0))
            st_start = duration - 1.45
            st_end = duration - 0.55
            if st_start <= t <= st_end:
                mid = (st_start + st_end) * 0.5
                half = max(0.05, (st_end - st_start) * 0.5)
                stinger = clamp01(
                    (1.0 - abs(t - mid) / half) * (0.65 + 0.35 * math.sin(t * 63.0))
                )
            else:
                stinger = 0.0

            b1 = math.exp(-((t - 3.6) ** 2) / 0.03)
            b2 = math.exp(-((t - 6.8) ** 2) / 0.045)
            sg = 0.95 if (st_start <= t < st_end and math.sin(t * 47.0) > 0.25) else 0.0
            raw_g = max(b1 * 0.75, b2 * 0.9, sg)
            glitch = clamp01(raw_g if raw_g > 0.22 else 0.0)

            close_win = 0.55
            if t >= duration - close_win:
                openness = max(0.0, (duration - t) / close_win)
            elif stinger > 0.15:
                openness = 1.0
                blinking = False
            else:
                if not blinking and now >= next_blink:
                    blinking = True
                if blinking:
                    openness -= lerp(0.35, 0.45, tension)
                    if openness <= 0.0:
                        openness = 0.0
                        blinking = False
                        next_blink = now + lerp(1.5, 0.9, tension)
                elif openness < 1.0:
                    openness = min(1.0, openness + 0.28)

            jitter = 0.5 + 0.5 * math.sin(step * lerp(0.55, 1.15, clamp01(tension + stinger)))
            step += 1.0

            cols, lines = get_size(132, 36)
            frame = render_eye(
                cols - 1, lines - 1, openness, jitter, t, tension, glitch, stinger
            )
            sys.stdout.write("\033[H" + frame)
            sys.stdout.flush()
            time.sleep(0.05)

        cols, lines = get_size(132, 36)
        end_frame = render_eye(
            cols - 1, lines - 1, 0.0, 0.0, duration, 1.0, 0.0, 0.0
        )
        sys.stdout.write("\033[H" + end_frame)
        sys.stdout.flush()
        time.sleep(0.15)
    finally:
        sys.stdout.write("\033[?25h\033[2J\033[H\033[0m")
        sys.stdout.flush()

    spawn_empty_terminals(count=10, hold_seconds=2.0)


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "--empty-hold":
        sec = float(sys.argv[2]) if len(sys.argv) >= 3 else 2.0
        time.sleep(sec)
        sys.exit(0)

    if "--spawned" not in sys.argv:
        open_in_terminal_window()

    run_main(10.0)
