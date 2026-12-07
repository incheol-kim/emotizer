[한국어](README.md) · **English** · [日本語](README.ja.md)

# emotizer

A collection of programs that draw expression onto MIDI performances.

| Folder | What | State |
|---|---|---|
| `string/` | **[String Emotizer](https://github.com/incheol-kim/emotizer/tree/main/string).** Draws expression (CC11), modulation (CC1) and vibrato (CC21) curves onto string tracks, with a trained model. You look, listen and save in the browser, or do it all in one command | A first version runs: the page, playback, saving, the command line, and an engine that draws with a trained model. Listening and refining remain |

**Download:** if you do not use git, take the [zip file of String Emotizer 0.0.3](https://github.com/incheol-kim/emotizer/archive/refs/tags/v0.0.3.zip) (about 45 MB) and unpack it. The manual below says how to use it; the other versions, and what changed in each, are under [Releases](https://github.com/incheol-kim/emotizer/releases).

## Documents

- **String Emotizer manual: <https://incheol-kim.github.io/emotizer/string/docs/manual.en.html>** (a quick start, every part of the page, pictures). The same manual is in the repository as one file, `string/docs/manual.en.html`
- `string/README.en.md`: how to use the String Emotizer, in short
- `string/docs/render-research.md`: what the render engine rests on (the data, the research, the licences, what was seen in the data; in Korean)
- `string/docs/licenses.md`: where what is shipped or fetched comes from, and its licences (in Korean)

## Licence

MIT (`LICENSE`). What comes with it from others (the SoundFont of the preview, among them) keeps its own licence, listed in `string/docs/licenses.md`.
