"""偽のBlueZを相手に、bt-keyboard-pairを起動から終了まで通しで確かめる。"""

import os
import subprocess
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

TESTS = Path(__file__).resolve().parent
COMMAND = TESTS.parent / "bin" / "bt-keyboard-pair"
TIMEOUT = 45
PICK_FIRST = [("[1]", "1")]


@dataclass
class Case:
    """1つのシナリオと、期待する結果。"""

    scenario: str
    steps: list[tuple[str, str]]
    """(画面に出るのを待つ文字列, 打ち込む行)の並び。"""
    exit_code: int
    shown: list[str] = field(default_factory=list)
    not_shown: list[str] = field(default_factory=list)
    called: list[str] = field(default_factory=list)
    not_called: list[str] = field(default_factory=list)


CASES = [
    Case("passkey", PICK_FIRST, 0, ["000042", "完了しました"], ["TestMouse"], ["Set Trusted True", "call Connect"], ["RemoveDevice"]),
    Case("justworks", PICK_FIRST, 0, ["完了しました"], ["を打ち"], ["Set Trusted True"], ["RemoveDevice"]),
    Case("legacy", PICK_FIRST, 0, ["012345", "完了しました"], [], ["Set Trusted True"]),
    Case("legacyreq", PICK_FIRST, 0, ["を打ち", "完了しました"], [], ["agent RequestPinCode accepted"]),
    Case("confirm_y", [*PICK_FIRST, ("000007", "y")], 0, ["完了しました"]),
    Case("confirm_n", [*PICK_FIRST, ("000007", "n")], 1, ["失敗しました"], ["完了"], ["Error.Rejected"], ["Trusted"]),
    Case("fail", PICK_FIRST, 1, ["Authentication Failed"], ["完了"], [], ["Trusted"]),
    Case("flap", PICK_FIRST, 1, ["登録を消しました"], ["完了"], ["RemoveDevice"]),
    Case("nobond", PICK_FIRST, 1, ["登録を消しました"], ["完了"], ["RemoveDevice"]),
    Case("registered", [("登録済み", "1"), ("[y/N]", "y"), ("[2]", "2")], 0, ["000042", "完了しました"], [], ["RemoveDevice"]),
    Case("noicon", PICK_FIRST, 0, ["TestKB", "完了しました"], ["TestMouse"]),
    Case("inprogress", PICK_FIRST, 0, ["In Progress", "完了しました"]),
    Case("stranger", PICK_FIRST, 0, ["完了しました"], [], ["agent RequestAuthorization org.bluez.Error.Rejected"]),
    Case("showall", [("[1]", "a"), ("TestMouse", "9"), ("ありません", "q")], 1, ["中止"], [], [], ["call Pair"]),
    Case("off", [], 1, ["オフ"], [], [], ["StartDiscovery"]),
]


def operate(case: Case, env: dict[str, str]) -> tuple[int, str]:
    """コマンドを起動して手順どおりに打ち込み、終了コードと画面の内容を返す。"""
    with tempfile.NamedTemporaryFile("w") as screen:
        command = subprocess.Popen([COMMAND], env=env, stdin=subprocess.PIPE, stdout=screen,
                                   stderr=subprocess.STDOUT, text=True)
        steps = list(case.steps)
        deadline = time.monotonic() + TIMEOUT
        while command.poll() is None and time.monotonic() < deadline:
            if steps and steps[0][0] in Path(screen.name).read_text():
                command.stdin.write(steps.pop(0)[1] + "\n")
                command.stdin.flush()
            time.sleep(0.1)
        command.kill()
        command.communicate()
        return command.returncode, Path(screen.name).read_text()


def run(case: Case) -> tuple[int, str, str]:
    """専用のD-Busと偽のBlueZを用意してシナリオを実行し、終了コード、画面、操作の記録を返す。"""
    address = f"unix:abstract=bt-keyboard-pair-{os.getpid()}-{case.scenario}"
    env = os.environ | {"DBUS_SYSTEM_BUS_ADDRESS": address}
    with subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address", f"--address={address}"],
                          stdout=subprocess.PIPE, text=True) as daemon:
        daemon.stdout.readline()
        with subprocess.Popen(["/usr/bin/python3", TESTS / "fake_bluez.py", case.scenario], env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as bluez:
            ready = bluez.stdout.readline()
            exit_code, screen = operate(case, env) if ready == "ready\n" else (-1, "")
            bluez.kill()
            calls = ready + bluez.stdout.read()
        daemon.kill()
    return exit_code, screen, calls


class PairTest(unittest.TestCase):
    """全シナリオを並列に実行して検証する。"""

    def test_scenarios(self) -> None:
        """終了コード、画面の表示、BlueZへの操作が期待どおりであること。"""
        with ThreadPoolExecutor(len(CASES)) as pool:
            results = list(pool.map(run, CASES))
        for case, (exit_code, screen, calls) in zip(CASES, results, strict=True):
            with self.subTest(case.scenario):
                detail = f"\n--- 画面\n{screen}\n--- 操作\n{calls}"
                self.assertEqual(exit_code, case.exit_code, detail)
                self.assertNotIn("Traceback", screen + calls)
                for text in case.shown:
                    self.assertIn(text, screen, detail)
                for text in case.not_shown:
                    self.assertNotIn(text, screen, detail)
                for text in case.called:
                    self.assertIn(text, calls, detail)
                for text in case.not_called:
                    self.assertNotIn(text, calls, detail)


if __name__ == "__main__":
    unittest.main()
