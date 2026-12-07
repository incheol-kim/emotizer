[한국어](README.md) · [English](README.en.md) · **日本語**

# emotizer

MIDIの演奏に表情を描き込むプログラムの集まりです。

| フォルダ | 何か | 状態 |
|---|---|---|
| `string/` | **[String Emotizer](https://github.com/incheol-kim/emotizer/tree/main/string)。** 弦楽トラックに expression（CC11）・modulation（CC1）・vibrato（CC21）のカーブを、学習したモデルを使って描きます。ブラウザで見て、聴いて、保存でき、コマンド1行でもできます | 最初の版が動いています：画面、再生、保存、コマンド、学習したモデルで描くエンジン。聴いて磨いていく作業が残っています |

**ダウンロード：** git を使わない場合は、[String Emotizer 0.0.2 の zip ファイル](https://github.com/incheol-kim/emotizer/archive/refs/tags/v0.0.2.zip)（約45MB）を取得して展開します。使い方は下のマニュアルに、ほかのバージョンとバージョンごとの変更点は[リリース](https://github.com/incheol-kim/emotizer/releases)にあります。

## ドキュメント

- **String Emotizer マニュアル：<https://incheol-kim.github.io/emotizer/string/docs/manual.ja.html>**（クイックスタート、画面の項目ごとの説明、画像）。同じものが1つのファイルとして `string/docs/manual.ja.html` に入っています
- `string/README.ja.md`：String Emotizer の使い方（要約）
- `string/docs/render-research.md`：render エンジンの根拠（データ、研究、ライセンス、データから分かったこと。韓国語）
- `string/docs/licenses.md`：含めて使うもの、取得して使うものの出典とライセンス（韓国語）

## ライセンス

MIT です（`LICENSE`）。一緒に入っているほかの人のもの（試聴用のサウンドフォントなど）は、それぞれのライセンスに従い、`string/docs/licenses.md` に書いてあります。
