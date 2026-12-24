# omarchy-bt-keyboard-pair

[Omarchy](https://omarchy.org)でBluetoothキーボードをペアリングするコマンド、`bt-keyboard-pair`。ペアリング時に番号の入力を求める機種にも、求めない機種にも使える。

Omarchy公式のものではない。公式の不具合[omacom/omarchy#8485](https://github.com/omacom/omarchy/issues/8485)が直るまでの代わりとして作った。

## なぜ必要か

OmarchyのBluetoothパネルは、ペアリング用の番号を表示できない。常駐の`bt-agent`が「画面も入力もない機器」（`NoInputNoOutput`）として登録されているため。

そのため、番号の入力が必須のキーボードはパネルからつなげない。「ペアリング済み」と表示されても、接続と切断を繰り返して使えないことがある。

パネルに番号が表示されるようになれば、このコマンドは不要になる。

## 導入

```sh
git clone https://github.com/tmstack-io/omarchy-bt-keyboard-pair.git
ln -s "$PWD/omarchy-bt-keyboard-pair/bin/bt-keyboard-pair" ~/.local/bin/bt-keyboard-pair
```

`python-gobject`が必要。入っていなければ`sudo pacman -S python-gobject`で入れる。

削除するときは、`~/.local/bin/bt-keyboard-pair`とcloneしたフォルダを消す。ペアリング済みのキーボードには影響しない。

## 使い方

1. ターミナルで`bt-keyboard-pair`を実行する。
2. つなぎたいキーボードをペアリングモードにする。操作は機種ごとに違うので、キーボードの説明書を参照する。
3. 一覧に出たキーボードの番号を打ち、Enterを押す。
4. 6桁の番号が表示されたら、つなぎたいキーボードで打ち、Enterを押す。表示されない機種は何もしなくてよい。

```text
  [1] Example Keyboard  AA:BB:CC:DD:EE:FF
1
Example Keyboard とペアリングしています...

  つなぎたいキーボードで  012345  を打ち、Enterを押してください（約30秒以内）

接続が続くか確認しています...
完了しました。Example Keyboard を使えます。
```

| 入力 | 動作 |
|---|---|
| 一覧の番号 | そのキーボードをペアリングする。「登録済み」の機器は、確認のうえで登録を消す |
| `a` | キーボード以外も含め、すべての機器を表示する |
| `q` | 中止する |

すでにパネルで登録して使えなくなっているキーボードは、一覧で「登録済み」と出る。選んで登録を消し、もう一度ペアリングモードにしてやり直す。

## 仕組み

- 実行中だけ、番号を表示できるエージェント（`KeyboardDisplay`）としてBlueZに登録する。終了するとBlueZが登録を解除し、`bt-agent`に戻る。Omarchyの設定は変更しない。
- 選んだ機器以外からのペアリング要求は拒否する。
- ペアリング後に接続が8秒続かなければ失敗とみなし、登録を消す。

## 動作確認

Omarchy 4.6.2（BlueZ 5.88）で、番号の入力が必要なキーボードをペアリングできることを確かめている。番号の入力が不要な機種は、下記のテストでだけ確かめている。

## テスト

```sh
python3 -m unittest discover tests
```

専用のD-Bus上で偽のBlueZを相手に動かすので、実際のBluetooth機器や登録には影響しない。約30秒かかる。
