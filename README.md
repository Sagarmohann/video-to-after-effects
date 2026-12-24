# video-to-after-effects

Work out how a video's motion was made, then get it as an editable After Effects comp.

It finds every cut, lays consecutive frames out for study, tracks an element, fits the ease curve of its move, and writes an After Effects script with real layers, keyframes and matching eases.

```
$ python3 v2ae.py track in.mp4 --roi 40,250,1200,220 --from 0.3 --to 1.6 --into blueprint.json --name card
position  [190.01, 360.0] -> [1090.0, 360.0]  0.483-1.248 s (23.0 frames)  cubic-bezier(0.746, 0.073, 0.148, 0.953)  error 0.1%
added layer 'card'
```

That is the output from the test video, whose true move is 190 to 1090 px. Played back, the rebuilt move stays within 2.2 px of the original.

## Four steps

```bash
python3 v2ae.py start in.mp4 -o blueprint.json
python3 v2ae.py sheet in.mp4 --from 1.0 --to 1.8 -o sheet.png
python3 v2ae.py track in.mp4 --roi x,y,w,h --from 1.0 --to 1.8 --into blueprint.json --name card
python3 v2ae.py jsx blueprint.json -o build.jsx
```

Then in After Effects: **File > Scripts > Run Script File** and pick `build.jsx`. You get a new comp with the video as a guide layer, a marker on every cut and one layer per tracked element. It never saves your project, and one undo removes it.

The [skill file](skills/video-to-after-effects/SKILL.md) holds the full study method for an AI agent. It is worth reading as a person too.

## Install

As an agent skill, with the [skills CLI](https://skills.sh):

```bash
npx skills add sagarmohansingh02-cloud/video-to-after-effects
```

Or clone it and use the script directly:

```bash
git clone https://github.com/sagarmohansingh02-cloud/video-to-after-effects
```

It needs Python 3.9+, `numpy` (`pip install numpy`) and [ffmpeg](https://ffmpeg.org) on your PATH.

## Status and limits

- **Not yet run inside After Effects.** The generated script is tested against a stand-in for After Effects' scripting model. If it fails on your version, please open an issue with the error text.
- Tracking needs an element on a fairly plain background. It does not follow objects through live footage, 3D turns or changing shapes, and it does not measure rotation.
- It is not one click. You choose what to track, and set the real text and fonts.

Only study videos you have the right to use.

## Test

```bash
python3 tests/test_v2ae.py    # also needs Node.js
```

## Credits

The approach of finding the cuts, studying consecutive frames and then rebuilding is shared with [reverse-any-video](https://github.com/heygen-com/hyperframes/tree/main/skills/reverse-any-video) by HeyGen, which rebuilds a video as a HyperFrames project. video-to-after-effects is a separate tool with its own code, and it builds After Effects comps. It is not affiliated with HeyGen or Adobe.

## License

[MIT](LICENSE)
