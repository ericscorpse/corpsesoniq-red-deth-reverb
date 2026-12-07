# Red Deth Reverb

A reverb that will not hold still, for Akai MPC standalone. By Corpsesoniq.

Decay is not a knob position here. It is a sixteen-step sequence, walked in time with the host.

```
in -> [ LOW  ] -> tank (step i + 0*spread) -.
   -> [ MID  ] -> tank (step i + 1*spread) -+-> GRIT (armed steps only) -> out
   -> [ HIGH ] -> tank (step i + 2*spread) -'
```

## The idea

Three bands read the same sequence at different offsets. SPREAD is how far apart they drift:
at zero all three read the same step, wound up they are four steps apart and pulling in
different directions, so the lows are still blooming while the highs have already slammed
shut. That is where the movement comes from, and it is one knob.

GRIT is a second sixteen-step lane of on/off. The distortion bites on the steps you arm and
nowhere else.

## Controls

| Control | What it does |
|---|---|
| Output | Level. Unity at the default position, about +6 dB above (SET tab) |
| Mix | Dry to wet |
| Size | Scales every delay line; a cupboard to a cathedral |
| Rate | How long a step lasts: 1/1 down to 1/32, synced to the host |
| Spread | How far the three bands drift apart in the sequence |
| Drive | How hard an armed step distorts |
| Cutoff | A resonant lowpass on the wet path, 60 Hz to 18 kHz |
| Reso | Its resonance. Sits ahead of the grit, so it drives the distortion |
| Tone | Damping. How fast the tail darkens as it decays (SET tab) |
| Run | HOLD freezes the playhead on the current step |
| Bands | SPLIT for three bands, FULL for one tank on everything |
| Grit | Arms the distortion lane |
| Freeze | Infinite decay, input muted. The tail hangs |
| Length | 1 to 16 steps |
| Step 1-16 | The decay of each step, shown in seconds |
| Grit 1-16 | Which steps distort |

## How it is built

**The tanks.** One four-line feedback delay network per band, Householder mixing - the mix is
a sum and four subtractions rather than a matrix multiply, which is what makes three of them
affordable on an ARM core. Line lengths are mutually prime so the echoes never collapse into a
flutter. Two Schroeder allpasses diffuse the input first; without them a transient arrives at
the tank still a transient and the first few milliseconds sound like slapback.

Each band gets its own character: the lows run longest and damp least, the highs are short and
dark. Without that the three bands sound like one reverb in triplicate.

**The stereo.** One tank per band serves both channels, taking left from two delay lines and
right from the other two. Far cheaper than two whole tanks, and it still comes out wide,
because those lines are different lengths.

**The step boundary.** A feedback gain that jumps is a click, and this changes sixteen times a
bar, so every gain walks to its new value over 20 ms - slow enough to be silent, fast enough
that a 1/16 at 170 bpm still lands on time.

**Timing.** Locked to the host's musical position while it is playing, so the sequence lines up
with the bar instead of drifting from wherever the plugin loaded. The host only reports a tempo
while its sequencer runs, so when there is none the sequence free-runs at 120 rather than
stopping dead and looking broken.

Realtime rules kept throughout: no allocation, no locks, no I/O and no transcendental functions
in any per-sample path. `tan()` and `pow()` appear once per block. Every state that can ring is
denormal-flushed, which matters more on ARM than on a desktop.

## Measured

Host simulator, 44.1 kHz, against its -12 dBFS test signal:

- Clean pass, 20 checks, 0 warnings, 0 failures
- 0.19% CPU per block average on a desktop core
- The sequence is audible, not notional: with two steps alternating long and short at 1/4,
  the output envelope swings **10.5 dB** and repeats at 1.12 Hz against a predicted 1.00 Hz,
  which is inside one FFT bin at that length
- SPREAD genuinely separates the bands: the low-to-mid envelope lag moves from -335 ms at
  spread 0 to +510 ms at spread 100
- GRIT only bites when armed: harmonics sit at **-69.9 dB** with the lane off and **-16.6 dB**
  with it on
- All eight programs land between -10.4 and -3.1 dBFS; nothing clips

## The panel

Three pages.

**DETH** is the plate: seven knobs in a 2-3-2 stagger - MIX, SIZE, RATE, SPREAD, DRIVE,
CUTOFF, RESO - and four rockers under the OLED for RUN, SPLIT, GRIT and FREEZE. The OLED shows
the sequence live: sixteen decay bars, the grit lane as dots beneath them, and a playhead
running along the bottom. **The grit dots are tappable** - arm a step where you can see it,
rather than on a page of its own.

**STEPS** is the decay sequence, sixteen bars across the screen. Sixteen controls is exactly
one full set of Q-Links, which is why it gets a page to itself: one knob per step, nothing
left over.

**SET** holds Tone, Output and Length - the two controls the panel gave up to make room for
the filter, plus the sequence length.

The display runs cyan against the plate's red rather than with it. That is one constant,
`OLED_INK` at the top of `make_skin.py`: set it to `BLOOD` for a panel that matches the wave
instead of cutting against it, and rebuild.

The plate, the knob and the two rocker states are Eric's, generated with Gemini. The film
strips are built from them: the knob by rotating the single source image across its sweep, the
rocker by stacking the two states. Everything inside the OLED is drawn by `make_skin.py`.
The artwork reworks Hokusai's *Great Wave off Kanagawa*, which has been public domain since
long before any of us.

## Not done yet

- Not yet run on hardware. Everything above is the offline simulator and its preview
  renderer, which resolves the skin the way the firmware does but cannot prove the firmware
  parses it.

## Programs

Twenty-four.

*The first eight:* Red Deth, Gated Tide, Three Bands Pulling Apart, Slam Shut, Cathedral
Stutter, Skeleton Key, The Great Wave, Hold Still.

*For drums:* Snare Only, Backbeat Bloom, Off Grid, Hat Shimmer, Breakbeat Cave, Kick Ducked,
Trash Compactor, Every Fourth.

*Longer shapes:* Tide Going Out, Drowning, Morse, Thirty Three Six Nine, Half Light, Rust,
One Long Breath, Hailstorm.

All twenty-four land between -12.2 and -4.1 dBFS against the simulator's -12 dBFS test
signal; nothing clips.

## Licence

MIT - see `LICENSE`. There is no third-party code in this project: the engine, the sequencer
and the skin generator were written for it. The artwork is Eric's, generated with Gemini, and
reworks Hokusai's *Great Wave off Kanagawa*, which has been in the public domain since long
before any of us. Details in `skin-src/art/ASSET-NOTES.txt`.

## Requirements

MPC OS 3.10.1 or later, with External plugin support enabled:
Preferences -> Enhancements (Beta) -> Enable Enhancements and External Plugin Support.
