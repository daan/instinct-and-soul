"""
tune.py — interactive tuner for the pebble (StickS3 + Unit-Synth).

    tune creatures/pebble/<condition>

Commands:
    deploy [seed|<path>]     the shared seed (default) or any instinct file
    restcheck                calibrate the episode sense: 1 line/s of the
                             body's rest/handled judgment and the numbers
                             it rests on — table, still hand, gentle hand
    bendcheck                does pitch bend / vibrato reach the synth? (5 steps)
    synthcheck               Grove 5V + TX-pin hunt (silent-synth triage)
    note [ch] [n] [ms] [vel] one note (default ch0 C4 500ms vel90)
    program [ch] [prog]      set a GM instrument, play a test note
    mastervol [v]            GM master volume (SysEx)
    vbat                     live battery
    imulog                   live accel/gyro means (which axis is which)
    off                      silence the synth

Tuner deploys carry no version tag, so they land at once — the rest gate
only holds back the spine's rewrites.
"""

import os

from textual.app import ComposeResult
from textual.widgets import Input, RichLog, Static

from instinct_and_soul.harness import TuneAppBase, format_recipe
from recipes import RECIPES, INSTINCT_IDLE

HERE = os.path.dirname(os.path.abspath(__file__))
SEED = os.path.join(HERE, "seed_instinct.py")

PLACEHOLDER = ("deploy [seed|path] | restcheck | synthcheck | bendcheck | note [ch] [n] [ms] [vel] "
               "| program [ch] [prog] | mastervol [v] | vbat | imulog | off")


def clamp(v, lo, hi):
    return max(lo, min(hi, int(v)))


class PebbleTuner(TuneAppBase):
    INITIAL_INSTINCT = INSTINCT_IDLE
    STATUS_LABEL = "pebble"

    def compose(self) -> ComposeResult:
        yield Static("● disconnected", id="status")
        yield RichLog(id="log", highlight=True, markup=True)
        yield Input(placeholder=PLACEHOLDER, id="input")

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        line = event.value.strip()
        event.input.clear()
        self.history_index = -1
        if not line:
            return
        self.cmd_history.append(line)
        if self.board_ws is None:
            self.log_msg("no board connected", style="yellow")
            return

        parts = line.split()
        cmd = parts[0].lower()

        def arg(i, lo, hi, default):
            return clamp(parts[i], lo, hi) if len(parts) > i else default

        try:
            if cmd == "deploy":
                path = SEED if len(parts) < 2 or parts[1] == "seed" else parts[1]
                try:
                    with open(path) as f:
                        code = f.read()
                    compile(code, path, "exec")
                except OSError:
                    self.log_msg("no such file: {}".format(path), style="yellow")
                    return
                except SyntaxError as e:
                    self.log_msg("syntax error: {}".format(e), style="yellow")
                    return
                self.log_msg("deploying {} ({} bytes)".format(path, len(code)), style="cyan")
            elif cmd == "note":
                code = format_recipe(RECIPES["note"], ch=arg(1, 0, 15, 0),
                                     note=arg(2, 0, 127, 60), ms=arg(3, 10, 8000, 500),
                                     vel=arg(4, 1, 127, 90))
            elif cmd == "program":
                code = format_recipe(RECIPES["program"], ch=arg(1, 0, 15, 0),
                                     prog=arg(2, 0, 127, 89))
            elif cmd == "mastervol":
                code = format_recipe(RECIPES["mastervol"], v=arg(1, 0, 127, 75))
            elif cmd in ("restcheck", "synthcheck", "bendcheck", "vbat", "imulog", "off"):
                code = format_recipe(RECIPES[cmd])
            else:
                self.log_msg("unknown command: {}".format(cmd), style="yellow")
                return
        except Exception as e:
            self.log_msg("error: {}".format(e), style="yellow")
            return

        self.log_msg(line, style="cyan")
        await self.board_ws.send(code)


if __name__ == "__main__":
    PebbleTuner().run()
