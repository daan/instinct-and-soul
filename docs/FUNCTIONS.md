# Instinct as functions, edits as operations

Design notes, 2026-12-04. Nothing here is built. It records where the
discussion landed while playing the pebble's secret game, so the design can
be judged before any code is written.

## Why

Today the soul rewrites the whole instinct at every reflection. On the
secret pebble (`gemini-pro-latest`, thinking budget 8192) that is:

- 31 to 43 s per reflection, about 6,400 output tokens (thinking included;
  the split is not measured);
- about 260 lines retyped to change the 5 that hold the new secret;
- retyping errors: v8 on 2026-12-04 crashed on "local variable referenced
  before assignment";
- after a failed round the choice is a full rewrite or NO UPDATE. Twice it
  chose NO UPDATE and kept a secret that was too hard.

The same structure that makes edits cheap also makes the instinct readable
and hand-tweakable, which is the second goal.

## The idea in one paragraph

The instinct stays a plain (Micro)Python script. It is written as a
collection of small functions in the Hamilton style: a function's name is the
value it produces, and its arguments name the values it needs. The soul no
longer returns a file. It returns a short list of operations on that
collection: tweak a number, replace a function, add one, remove one. The
laptop applies the operations, checks the result, and sends the board one
ordinary file, as today.

## A function

```python
def held(tremor, moved, s, HELD=0.8, FREE=0.5, AFTER_S=0.3):
    """In a hand, or on the table."""
    ...
    return True  # or False
```

| Part | Meaning |
|---|---|
| name (`held`) | the value this function produces, once per tick |
| lowercase arguments | **external** variables: values that come from elsewhere |
| UPPERCASE arguments with a default | **internal** variables: this function's tweaks |
| `s` | this function's private memory, kept between ticks |
| first docstring line | what it is for; the title of its card |

There is no other syntax: no decorators, no classes, no wiring file.

### External variables (results)

A lowercase argument is the output of the function with that name, or one of
the few values the body supplies:

| From the body | Meaning |
|---|---|
| `accel`, `gyro` | raw IMU, this tick |
| `now`, `dt` | time in seconds, and seconds since the last tick |
| `s` | the function's own memory |

Everything else is another function's result, for example `tremor`, `pose`,
`spin` (the magnitude of the gyro), `held`, `warmth`. A value is computed
once per tick and handed to every function that asks for it. Functions do
not call each other.

### Internal variables (tweaks)

Uppercase arguments are numbers that shape one function: louder, faster,
more tolerant. They are the things a `set` operation changes and the things
a slider shows. A function must read every tweak it declares.

### Memory

`s` is a dict that belongs to one function and survives ticks. It also
survives a `replace` of that function, so a counter or a timer is not lost
when the body changes. State shared between functions is not allowed; it is
passed as a result instead.

## How it runs

Synchronous dataflow: on every tick each function runs once, in an order
derived from who needs whom. The laptop derives the order and writes it out
as one loop ("flattening"). The board never sees a graph, only:

```python
async def run():
    ...functions...
    while True:
        accel, gyro = Imu.getAccel(), Imu.getGyro()
        tremor = f_tremor(gyro, S["tremor"])
        held   = f_held(tremor, moved, S["held"], *P["held"])
        ...
        await asyncio.sleep_ms(20)
```

The body's own frame (episodes, rest, swapping at rest) stays in the
runtime, outside the functions, as it is now.

## The secret pebble as functions

| Function | Needs | Tweaks | Gives |
|---|---|---|---|
| `tremor` | gyro | | hand shiver, dps |
| `pose` | accel, gyro | | which way is up |
| `spin` | gyro | | turning speed, dps |
| `moved` | pose, spin | MOVED_DEG, MOVED_DPS | left where it lay? |
| `held` | tremor, moved | HELD, FREE, AFTER_S | in hand or on the table |
| `warmth` | pose, spin | LEVEL_DEG | 0..1, and "on it" — **the secret** |
| `found` | warmth, held | WAIT_S | searching / on it / found |
| `ticks` | warmth, found | | warmer = faster, higher |
| `stay` | found | | the three "keep it" notes |
| `pad` | spin, held | NOTE, GAIN | loudness of the pad |
| `greet` | held | HELLO, BYE | hello and goodbye notes |
| `call` | held, now | AFTER_S, EVERY_S, MAX | call when alone |
| `summary` | held, spin, pose, found | QUIET_DPS, LIVELY_DPS | the `HOLD` line |

A new secret replaces `warmth` and nothing else. Lowering the bar is one
`set` on `warmth` or `found`.

## Operations

The soul answers with a rationale and a list of operations, cheapest first:

| Operation | Does | Rough output |
|---|---|---|
| `set` | change tweaks of one function | tens of tokens |
| `replace` | new code for one function; name and memory kept | one function |
| `add` | a new function | one function |
| `remove` | delete a function | a name |
| `note` | add or change lines in a named section of the experience file | a few lines |
| `rewrite` | the whole collection, as today | everything |

- The rationale becomes the `UPDATE:` line. No operations means NO UPDATE.
- The prompt asks for the cheapest operation that does the job.
- `rewrite` stays allowed so the soul is never boxed in; it is just the
  expensive choice.
- Hand tweaks are the same operations with a different author.

### Checks before anything reaches the board

1. Every function compiles.
2. Every lowercase argument resolves to a function or a body value.
3. No cycles.
4. Every declared tweak is read.
5. A dry run on recorded motion (the smoke test) does not raise.

A failure goes back to the soul as an error. The board keeps what it had.

### Record

Every operation is logged with its author (soul or hand), and a full
flattened file is saved per version as now. A hand tweak also appears in the
journal, so the soul does not reason about a change it never made.

## Reading the creature

Speed is one reason for this design. The other is that the creature becomes
readable, to the person and to the paper, without any extra tooling:

- **Every piece has a name and a purpose.** The collection is a table of
  contents: what the creature senses, what it decides, what it does.
- **Every number is visible and labelled** as a tweak of one function, with
  its current value and who last set it.
- **An edit reads as a sentence**: "v7: `warmth` replaced; `found` WAIT_S
  1.5 to 1.0", not a 260-line diff.
- **History is per function.** Which functions the soul keeps rewriting,
  which it never touches, which it added and later removed. Across fifty
  versions that is a picture of what the soul attends to.
- **Live values.** With the value stream, each function's result can be
  watched while the pebble is in the hand: held, warmth 0.8, on it.
- **Hand tweaks are possible and attributed.** A person can move a number
  or edit one function, and the record says it was them.
- **Functions can be tried alone** on recorded motion, so a claim such as
  "this detects a slow spin" can be checked.

Most of this needs only the function form and the operation log, so it is
there before any card view exists.

## What it costs to build

| Piece | Where | Size |
|---|---|---|
| The seed rewritten as functions | creature folder | the seed, reshaped |
| Flattener: read signatures, order, write one file | laptop | small |
| Operations in the reflection reply, and the checks | laptop | medium |
| "Set this number" without a restart | board runtime | small |
| Stream of each function's value | board runtime | small |
| Card view with sliders (QML, as in put-that-there) | laptop | parked |

The board runtime changes only for the last two rows, and only to make
sliders and live values possible. Soul edits work without them.

## What this is not

- Not a graph engine on the board.
- Not a palette of ready-made boxes. The collection starts as the seed's own
  functions and grows from what the soul writes. "A tool in scope is an
  invitation to use it."
- Not a grammar for behaviour. It constrains how an edit is made, not what a
  function may contain.
- Not Hamilton the library. Its convention is borrowed; it could still draw
  the graph on the laptop, if type hints are added.

## Open questions

1. **Acts.** Does an acting function return its acts (notes, journal lines)
   for the loop to carry out, or call `Synth` and `send` itself? Returning
   keeps every function testable without a synth. Leaning: return.
2. **One speaker, many voices.** When `ticks`, `stay`, `greet` and `call`
   all want to sound, who wins? Order in the collection, as in the boids
   rules, is the simplest answer.
3. **Events.** Today's seed has `begin` / `feel` / `end`. In a tick model a
   pick-up is an edge on `held`. Is that enough, or do functions need a way
   to say "run me only while held"?
4. **Memory on replace.** `s` survives a `replace`. What if the new body
   expects different keys?
5. **When edits land.** Soul edits wait for rest, as now. Should a `set`
   from the soul apply at once? Hand tweaks should.
6. **Where the time goes.** Measure thinking against writing before
   building; it sets the ceiling on what small outputs can save.
7. **Streaming.** With functions, each could go live the moment it is
   complete. Worth it only if question 6 says writing dominates.
8. **Loop cost.** Does the flattened loop hold 20 ms on the StickS3 with
   this many small calls?

## Order of work, if it goes ahead

1. Time one reflection: thinking against writing.
2. Rewrite the secret seed as functions; flatten; show that the offline
   smoke test gives the same journal as today's seed.
3. Operations and checks in the reflection reply, for the secret condition
   only. Compare seconds and tokens with today.
4. Board: live `set` and the value stream.
5. The card view.
