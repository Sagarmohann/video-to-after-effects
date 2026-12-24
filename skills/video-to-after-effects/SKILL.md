---
name: video-to-after-effects
description: Study how a video is built by measuring it frame by frame, then rebuild its motion as an editable After Effects comp. Finds cuts, makes contact sheets of consecutive frames, tracks an element, fits its ease as a cubic-bezier and writes a script with real layers and keyframes. Use to reverse engineer, analyse, recreate or learn from motion graphics, titles, UI animation or edits.
---

# Video to After Effects

Measure, don't guess. A move described as "a smooth slide" teaches nothing. "190 to 1090 px in 22 frames, cubic-bezier(.75,.07,.15,.95)" can be rebuilt.

Study videos the person has the right to use, and rebuild the technique, not someone's logo or footage.

```bash
T=<skill>/scripts/v2ae.py
python3 $T start in.mp4 -o blueprint.json                       # size, fps, every cut
python3 $T sheet in.mp4 --from 1.0 --to 1.8 -o sheet.png        # consecutive frames, then look at them
python3 $T track in.mp4 --roi 40,250,1200,220 --from 1.0 --to 1.8 --into blueprint.json --name card
python3 $T jsx blueprint.json -o build.jsx                      # then run it from After Effects
```

Needs ffmpeg and numpy. Everything stays on this machine.

## The method

1. **Start.** Run `start`. If it warns about a variable frame rate, make a constant copy first.
2. **Read every shot.** Make a sheet for each shot, then dense sheets (every frame) wherever something enters, leaves or changes. Sheets a quarter second apart miss the 1 to 3 frame details that make motion feel good.
3. **Write the shot down** before measuring: what is on each layer, back to front; what moves; what the move says about the words or the product; how it hands over to the next shot.
4. **Track one move at a time.** Draw the box around the element's whole path, with some empty background on all sides. One element, one move, one plain background per box.
   - "poor fit" means two moves in one range. Split it at the turn, and use the same `--name` to join the parts.
   - "touches the edge of the box" means the box is too small.
   - "nothing stands out" means low contrast. Lower `--threshold`.
5. **Fill in what tracking cannot know.** Edit `blueprint.json`: real text and font (`font` is a PostScript name), corner `radius`, exact colours, `rotation` keys, image files, layer order (first is at the back).
6. **Build and compare.** The script makes a new comp with the video as a guide layer at 50% and a marker on every cut. Step through it against the guide and fix the blueprint, not the comp.

Only run the script in a person's After Effects if they asked you to. It adds one comp, never saves, and undoes in one step.

## Reading motion

- **Ease shape:** a slow wind-up, one or two very fast frames and a long settle reads as expensive. Symmetric ease-in-out reads as a template.
- **Exits are shorter than entrances.** Look for this first.
- **Cuts often hide mid-move.** Compare speed and direction in the last frames before a cut with the first frames after it.
- **Staggers are rarely even.** Note the frame gap between each item.
- **A hold is seldom still.** Look for a drift under 1 px per frame.
- **Ask why each move exists.** If you can't say what it tells the viewer, you haven't finished the shot.

## Blueprint

```json
{ "comp": {"name": "x", "width": 1920, "height": 1080, "fps": 30, "duration": 6},
  "reference": "/abs/in.mp4", "cuts": [2.0],
  "layers": [{"name": "card", "type": "box", "start": 0, "end": 2, "w": 400, "h": 240, "radius": 24, "color": [1, 0.4, 0.2],
    "keys": {"position": [{"t": 0.5, "v": [190, 360], "ease": [0.7, 0.1, 0.1, 1]}, {"t": 1.3, "v": [1090, 360]}]}}] }
```

Types: `box`, `ellipse`, `text`, `image`, `null`. Tracks: `position`, `scale` (percent), `rotation`, `opacity`. `ease` on a key shapes the move to the next key.

## Limits

Tracking compares the element with a plain background. It does not follow things over live footage, 3D turns, or shapes that change. Rotation is not measured. Rebuild those by eye from the sheets, and say which parts are estimates.
