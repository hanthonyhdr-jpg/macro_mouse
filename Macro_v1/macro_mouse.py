import ctypes
import json
import os
import re
import shutil
import sys
import threading
import time
import unicodedata
from pathlib import Path

APP_NAME = "MacroMouse"


def enable_dpi_awareness() -> bool:
    """Ativa DPI awareness por monitor (V2) para usar pixels físicos em todos os monitores.

    Deve ser chamada antes de criar janelas Tk e de capturar/reproduzir o mouse.
    Sem isso, o Windows virtualiza as coordenadas dos monitores com escala
    diferente da principal e os cliques saem deslocados na reprodução.
    """
    if os.name != "nt":
        return False
    win_dll = getattr(ctypes, "windll", None)
    if win_dll is None:
        return False
    try:
        fn = win_dll.user32.SetProcessDpiAwarenessContext
        fn.restype = ctypes.c_bool
        fn.argtypes = [ctypes.c_void_p]
        if fn(ctypes.c_void_p(-4)):  # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2
            return True
    except Exception:
        pass
    try:
        fn = win_dll.shcore.SetProcessDpiAwareness
        fn.restype = ctypes.c_long
        fn.argtypes = [ctypes.c_int]
        if fn(2) == 0:  # PROCESS_PER_MONITOR_DPI_AWARE
            return True
    except Exception:
        pass
    try:
        fn = win_dll.user32.SetProcessDPIAware
        fn.restype = ctypes.c_bool
        if fn():
            return True
    except Exception:
        pass
    return False


# Precisa rodar antes de qualquer janela Tk ou listener/reprodução de mouse.
enable_dpi_awareness()

from pynput import keyboard, mouse  # noqa: E402


def _resource_dir() -> Path:
    """Pasta de recursos: _MEIPASS quando congelado pelo PyInstaller, senão a pasta do script."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS).resolve()
    return Path(__file__).resolve().parent


def resource_path(*parts) -> Path:
    return _resource_dir().joinpath(*parts)


def _app_data_dir() -> Path:
    """Pasta de dados do usuário (%APPDATA%\\MacroMouse no Windows)."""
    appdata = os.environ.get("APPDATA")
    if appdata:
        base = Path(appdata)
    elif os.name == "nt":
        base = Path.home() / "AppData" / "Roaming"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
    return base / APP_NAME


BASE_DIR = Path(__file__).resolve().parent
RESOURCE_DIR = _resource_dir()
APP_DATA_DIR = _app_data_dir()
PRESETS_DIR = APP_DATA_DIR / "presets"
PRESETS_DIR.mkdir(parents=True, exist_ok=True)


def _legacy_presets_dir():
    """Pasta antiga de presets (ao lado do script ou do executável), se existir."""
    if getattr(sys, "frozen", False):
        candidate = Path(sys.executable).resolve().parent / "presets"
    else:
        candidate = BASE_DIR / "presets"
    try:
        if candidate.resolve() != PRESETS_DIR.resolve() and candidate.is_dir():
            return candidate
    except OSError:
        pass
    return None


def migrate_legacy_presets():
    """Copia presets da pasta antiga para %APPDATA% sem apagar nem sobrescrever originais."""
    legacy_dir = _legacy_presets_dir()
    if legacy_dir is None:
        return 0
    copied = 0
    for path in sorted(legacy_dir.glob("*.json")):
        destination = PRESETS_DIR / path.name
        if destination.exists():
            continue
        try:
            shutil.copy2(path, destination)
            copied += 1
        except OSError:
            continue
    return copied


try:
    migrate_legacy_presets()
except Exception:
    pass

KNOWN_EVENT_TYPES = ("move", "click", "scroll")

# --------------------------------------------------------------------------- #
# Reprodução de mouse via Win32 (SetCursorPos + SendInput)
# Usa o desktop virtual inteiro em pixels físicos: funciona com múltiplos
# monitores, inclusive monitores à esquerda/acima do principal (coordenadas
# negativas), e não depende do pyautogui.
# --------------------------------------------------------------------------- #
_INPUT_MOUSE = 0
_MOUSEEVENTF_LEFTDOWN = 0x0002
_MOUSEEVENTF_LEFTUP = 0x0004
_MOUSEEVENTF_RIGHTDOWN = 0x0008
_MOUSEEVENTF_RIGHTUP = 0x0010
_MOUSEEVENTF_MIDDLEDOWN = 0x0020
_MOUSEEVENTF_MIDDLEUP = 0x0040
_MOUSEEVENTF_WHEEL = 0x0800
_MOUSEEVENTF_HWHEEL = 0x01000
_WHEEL_DELTA = 120
_BUTTON_FLAGS = {
    ("left", "down"): _MOUSEEVENTF_LEFTDOWN,
    ("left", "up"): _MOUSEEVENTF_LEFTUP,
    ("right", "down"): _MOUSEEVENTF_RIGHTDOWN,
    ("right", "up"): _MOUSEEVENTF_RIGHTUP,
    ("middle", "down"): _MOUSEEVENTF_MIDDLEDOWN,
    ("middle", "up"): _MOUSEEVENTF_MIDDLEUP,
}

if os.name == "nt":
    from ctypes import wintypes

    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_void_p),
        ]

    class _INPUTUNION(ctypes.Union):
        _fields_ = [("mi", _MOUSEINPUT)]

    class _INPUT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]

    _user32 = ctypes.windll.user32
    _user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
    _user32.SetCursorPos.restype = wintypes.BOOL
    _user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    _user32.GetCursorPos.restype = wintypes.BOOL
    _user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]
    _user32.SendInput.restype = wintypes.UINT

    def _move_cursor(x: int, y: int) -> None:
        if not _user32.SetCursorPos(int(x), int(y)):
            raise OSError(f"Não foi possível mover o cursor para ({x}, {y}).")

    def _get_cursor_pos():
        point = wintypes.POINT()
        if not _user32.GetCursorPos(ctypes.byref(point)):
            return None
        return int(point.x), int(point.y)

    def _send_mouse_input(flags: int, mouse_data: int = 0) -> None:
        inp = _INPUT(type=_INPUT_MOUSE)
        inp.u.mi = _MOUSEINPUT(
            dx=0,
            dy=0,
            mouseData=int(mouse_data) & 0xFFFFFFFF,
            dwFlags=int(flags),
            time=0,
            dwExtraInfo=None,
        )
        sent = _user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT))
        if sent != 1:
            raise OSError("Não foi possível enviar o evento de mouse (SendInput).")

else:
    def _move_cursor(x: int, y: int) -> None:
        raise OSError("Reprodução de mouse suportada apenas no Windows.")

    def _get_cursor_pos():
        return None

    def _send_mouse_input(flags: int, mouse_data: int = 0) -> None:
        raise OSError("Reprodução de mouse suportada apenas no Windows.")


def sanitize_preset_name(name: str) -> str:
    """Converte um nome livre em um nome de arquivo seguro (ASCII)."""
    normalized = unicodedata.normalize("NFKD", str(name or ""))
    ascii_name = normalized.encode("ascii", "ignore").decode("ascii")
    safe_name = re.sub(r"[^A-Za-z0-9_-]+", "_", ascii_name).strip("_")
    return re.sub(r"_+", "_", safe_name)


def list_presets():
    return sorted(PRESETS_DIR.glob("*.json"))


def format_duration(events) -> str:
    """Duração total de uma sequência, formatada em português."""
    if not events:
        return "—"
    try:
        total = max(float(ev.get("t", 0.0)) for ev in events)
    except (TypeError, ValueError, AttributeError):
        return "—"
    if total >= 60:
        minutes, seconds = divmod(int(round(total)), 60)
        return f"{minutes}m {seconds:02d}s"
    return f"{total:.1f}".replace(".", ",") + " s"


class MacroRecorder:
    def __init__(self, move_threshold: float = 0.02, min_distance: int = 4):
        self.move_threshold = move_threshold
        self.min_distance = min_distance
        self.events = []
        self.preset_name = None
        self.preset_created_at = None
        self._start_time = None
        self._last_move_time = 0.0
        self._last_pos = None
        self._recording = False
        self._stop_requested = False
        self._abort_event = threading.Event()
        self._mouse_listener = None
        self._key_listener = None

    # ------------------------------------------------------------------ util
    def _elapsed(self) -> float:
        return round(time.perf_counter() - self._start_time, 4)

    def clear(self):
        self.events = []
        self.preset_name = None
        self.preset_created_at = None

    def request_stop(self):
        """Solicita o fim da gravação ou reprodução em andamento."""
        self._stop_requested = True
        self._abort_event.set()

    # ------------------------------------------------------------- gravação
    def _on_move(self, x, y):
        if not self._recording:
            return
        now = time.perf_counter()
        if self._last_pos is not None:
            dx = x - self._last_pos[0]
            dy = y - self._last_pos[1]
            dist = (dx * dx + dy * dy) ** 0.5
            if (now - self._last_move_time) < self.move_threshold and dist < self.min_distance:
                return
        self._last_move_time = now
        self._last_pos = (int(x), int(y))
        self.events.append({
            "type": "move",
            "t": self._elapsed(),
            "x": int(x),
            "y": int(y),
        })

    def _on_click(self, x, y, button, pressed):
        if not self._recording:
            return
        self.events.append({
            "type": "click",
            "t": self._elapsed(),
            "x": int(x),
            "y": int(y),
            "button": button.name,
            "action": "down" if pressed else "up",
        })

    def _on_scroll(self, x, y, dx, dy):
        if not self._recording:
            return
        self.events.append({
            "type": "scroll",
            "t": self._elapsed(),
            "x": int(x),
            "y": int(y),
            "dx": int(dx),
            "dy": int(dy),
        })

    def _on_key_press(self, key):
        if key == keyboard.Key.f9:
            self._stop_requested = True
            return False

    def _stop_listener(self, listener):
        if listener is None:
            return
        try:
            listener.stop()
        except Exception:
            pass
        try:
            if listener is not threading.current_thread():
                listener.join(timeout=1.0)
        except Exception:
            pass

    def record(self):
        """Grava eventos do mouse até F9 ser pressionado (bloqueante)."""
        self.events = []
        self._stop_requested = False
        self._recording = True
        self._start_time = time.perf_counter()
        self._last_move_time = 0.0
        self._last_pos = None

        print("\nGravando... Pressione F9 para parar.")
        self._mouse_listener = mouse.Listener(
            on_move=self._on_move,
            on_click=self._on_click,
            on_scroll=self._on_scroll,
        )
        self._key_listener = keyboard.Listener(on_press=self._on_key_press)

        try:
            self._mouse_listener.start()
            self._key_listener.start()
            while not self._stop_requested:
                time.sleep(0.03)
        finally:
            self._recording = False
            self._stop_listener(self._mouse_listener)
            self._stop_listener(self._key_listener)

        print(f"Gravação finalizada. Total de eventos: {len(self.events)}")
        return self.events

    # --------------------------------------------------------------- presets
    def save_preset(self, name: str) -> Path:
        safe_name = sanitize_preset_name(name)
        if not safe_name:
            raise ValueError("Nome de preset inválido. Use letras ou números.")
        path = PRESETS_DIR / f"{safe_name}.json"
        created_at = time.strftime("%Y-%m-%d %H:%M:%S")
        payload = {
            "name": safe_name,
            "created_at": created_at,
            "event_count": len(self.events),
            "events": self.events,
        }
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        self.preset_name = safe_name
        self.preset_created_at = created_at
        return path

    def load_preset(self, path: Path):
        path = Path(path)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ValueError(f"Não foi possível ler o preset: {exc}") from exc
        if not isinstance(data, dict):
            raise ValueError("Formato de preset inválido.")
        events = data.get("events")
        if not isinstance(events, list):
            raise ValueError("O preset não contém uma lista de eventos.")

        valid_events = []
        for index, ev in enumerate(events, 1):
            if not isinstance(ev, dict) or ev.get("type") not in KNOWN_EVENT_TYPES:
                raise ValueError(f"Evento inválido no preset (posição {index}).")
            try:
                t = float(ev.get("t", 0.0))
                x = int(ev.get("x", 0))
                y = int(ev.get("y", 0))
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Coordenadas inválidas no preset (posição {index}).") from exc
            clean = dict(ev)
            clean["t"] = t
            clean["x"] = x
            clean["y"] = y
            valid_events.append(clean)

        self.events = valid_events
        self.preset_name = str(data.get("name") or path.stem)
        self.preset_created_at = data.get("created_at")
        print(f"Preset '{self.preset_name}' carregado ({len(self.events)} eventos).")
        return data

    # ----------------------------------------------------------- reprodução
    def play(
        self,
        repeat: int = 1,
        speed: float = 1.0,
        delay_between_loops: float = 0.5,
        countdown: float = 3.0,
        on_loop=None,
    ):
        """Reproduz a sequência. Retorna {'status': ..., 'loops': n}.

        status: 'completed', 'aborted', 'failsafe', 'empty' ou 'error'.
        """
        result = {"status": "completed", "loops": 0}
        if not self.events:
            print("Nenhum evento carregado para reproduzir.")
            result["status"] = "empty"
            return result

        speed = max(0.1, float(speed))
        repeat = int(repeat)
        delay_between_loops = max(0.0, float(delay_between_loops))
        countdown = max(0.0, float(countdown))
        infinite = repeat <= 0

        self._abort_event = threading.Event()
        self._stop_requested = False
        abort_event = self._abort_event

        def on_press(key):
            if key == keyboard.Key.f9:
                abort_event.set()
                return False

        key_listener = keyboard.Listener(on_press=on_press)
        key_listener.start()
        events_snapshot = [dict(ev) for ev in self.events]
        completed_loops = 0

        # Fail-safe: canto superior esquerdo do monitor principal, que fica em
        # (0, 0) no desktop virtual. Ignorado quando foi a própria macro que
        # colocou o cursor ali.
        last_programmatic = None
        failsafe_triggered = False
        pressed_buttons = set()

        def check_failsafe() -> bool:
            nonlocal last_programmatic
            pos = _get_cursor_pos()
            if pos is None:
                return False
            if pos == (0, 0):
                return last_programmatic != (0, 0)
            last_programmatic = None
            return False

        def wait_interruptible(seconds: float):
            deadline = time.perf_counter() + seconds
            while True:
                if abort_event.is_set():
                    return "aborted"
                if check_failsafe():
                    return "failsafe"
                remaining = deadline - time.perf_counter()
                if remaining <= 0:
                    return None
                abort_event.wait(min(0.05, remaining))

        def release_pressed_buttons():
            for button in list(pressed_buttons):
                try:
                    _send_mouse_input(_BUTTON_FLAGS[(button, "up")])
                except OSError:
                    pass
                pressed_buttons.discard(button)

        print("Iniciando em 3 segundos... (F9 ou canto superior esquerdo para abortar)")
        try:
            if countdown > 0:
                outcome = wait_interruptible(countdown)
                if outcome is not None:
                    if outcome == "failsafe":
                        print("\nAbortado pelo FailSafe (mouse no canto superior esquerdo).")
                        result["status"] = "failsafe"
                    else:
                        result["status"] = "aborted"
                    return result

            while not abort_event.is_set() and (infinite or completed_loops < repeat):
                loop_idx = completed_loops + 1
                if on_loop is not None:
                    try:
                        on_loop(loop_idx, None if infinite else repeat)
                    except Exception:
                        pass
                alvo = "infinito" if infinite else str(repeat)
                print(f"Repetição {loop_idx}/{alvo}...")

                prev_t = 0.0
                for ev in events_snapshot:
                    if abort_event.is_set():
                        break
                    if check_failsafe():
                        failsafe_triggered = True
                        break
                    dt = max(0.0, (ev["t"] - prev_t) / speed)
                    if dt > 0:
                        outcome = wait_interruptible(dt)
                        if outcome == "failsafe":
                            failsafe_triggered = True
                            break
                        if outcome == "aborted":
                            break
                    prev_t = ev["t"]

                    ev_type = ev["type"]
                    x = int(ev["x"])
                    y = int(ev["y"])

                    if ev_type == "move":
                        _move_cursor(x, y)
                        last_programmatic = (x, y)
                    elif ev_type == "click":
                        btn = ev.get("button", "left")
                        if btn not in ("left", "right", "middle"):
                            btn = "left"
                        action = "down" if ev.get("action") == "down" else "up"
                        _move_cursor(x, y)
                        last_programmatic = (x, y)
                        _send_mouse_input(_BUTTON_FLAGS[(btn, action)])
                        if action == "down":
                            pressed_buttons.add(btn)
                        else:
                            pressed_buttons.discard(btn)
                    elif ev_type == "scroll":
                        _move_cursor(x, y)
                        last_programmatic = (x, y)
                        dy = int(ev.get("dy", 0))
                        dx = int(ev.get("dx", 0))
                        if dy != 0:
                            _send_mouse_input(_MOUSEEVENTF_WHEEL, dy * _WHEEL_DELTA)
                        if dx != 0:
                            _send_mouse_input(_MOUSEEVENTF_HWHEEL, dx * _WHEEL_DELTA)

                if failsafe_triggered or abort_event.is_set():
                    break
                completed_loops += 1
                if not infinite and completed_loops >= repeat:
                    break
                if delay_between_loops > 0:
                    outcome = wait_interruptible(delay_between_loops)
                    if outcome == "failsafe":
                        failsafe_triggered = True
                        break
                    if outcome == "aborted":
                        break

            if failsafe_triggered:
                print("\nAbortado pelo FailSafe (mouse no canto superior esquerdo).")
                result["status"] = "failsafe"
            else:
                result["status"] = "aborted" if abort_event.is_set() else "completed"
        except OSError as exc:
            print(f"\nErro na reprodução: {exc}")
            result["status"] = "error"
            result["error"] = str(exc)
        finally:
            release_pressed_buttons()
            result["loops"] = completed_loops
            self._stop_listener(key_listener)

        print("Reprodução encerrada.")
        return result


def menu():
    recorder = MacroRecorder()
    while True:
        print("\n=== MACRO MOUSE ===")
        print(f"Eventos na memória: {len(recorder.events)}")
        print("1. Gravar sequência (parar com F9)")
        print("2. Reproduzir sequência")
        print("3. Salvar preset")
        print("4. Carregar preset")
        print("5. Listar presets")
        print("0. Sair")
        choice = input("Escolha: ").strip()

        if choice == "1":
            recorder.record()
        elif choice == "2":
            try:
                repeat = int(input("Repetições (0 = infinito): ").strip() or "1")
                speed = float(input("Velocidade (ex: 1.0, 1.5, 0.5): ").strip() or "1.0")
                interval = float(input("Pausa entre repetições em seg: ").strip() or "0.5")
                recorder.play(repeat=repeat, speed=speed, delay_between_loops=interval)
            except ValueError:
                print("Valores inválidos.")
        elif choice == "3":
            if not recorder.events:
                print("Nada gravado para salvar.")
                continue
            name = input("Nome do preset: ").strip()
            try:
                path = recorder.save_preset(name)
                print(f"Salvo em: {path}")
            except ValueError as e:
                print(e)
        elif choice == "4":
            presets = list_presets()
            if not presets:
                print("Nenhum preset encontrado.")
                continue
            for i, p in enumerate(presets, 1):
                print(f"{i}. {p.stem}")
            try:
                idx = int(input("Número do preset: ").strip()) - 1
                if 0 <= idx < len(presets):
                    recorder.load_preset(presets[idx])
                else:
                    print("Índice inválido.")
            except ValueError:
                print("Entrada inválida.")
        elif choice == "5":
            presets = list_presets()
            if not presets:
                print("Nenhum preset salvo.")
            else:
                print("Presets disponíveis:")
                for p in presets:
                    print(f" - {p.stem} ({p.name})")
        elif choice == "0":
            sys.exit(0)
        else:
            print("Opção inválida.")


def _setup_frozen_logging():
    """No executável com --windowed não há console; direciona saída para um log em %APPDATA%."""
    if not getattr(sys, "frozen", False):
        return
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
        stream = open(APP_DATA_DIR / "macro_mouse.log", "a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = stream
        if sys.stderr is None:
            sys.stderr = stream
    except Exception:
        pass


def main():
    _setup_frozen_logging()
    if "--cli" in sys.argv[1:]:
        menu()
        return
    try:
        from gui import main as gui_main
    except ImportError as exc:
        print(f"[ERRO] Não foi possível abrir a interface gráfica: {exc}")
        print("Verifique se o Tkinter está instalado ou execute com --cli.")
        sys.exit(1)
    gui_main()


if __name__ == "__main__":
    main()
