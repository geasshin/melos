"""Le Mac ne doit pas s'endormir quand le serveur tourne, et rien ne doit rester derrière."""
from melos.keepawake import KeepAwake


class FakeChild:
    def __init__(self, alive=True):
        self.alive = alive
        self.terminated = False

    def poll(self):
        return None if self.alive else 0

    def terminate(self):
        self.terminated = True
        self.alive = False

    def wait(self, timeout=None):
        self.alive = False
        return 0


def test_enabling_spawns_caffeinate_waiting_for_our_pid():
    calls = []
    child = FakeChild()

    def spawn(argv, **kwargs):
        calls.append(argv)
        return child

    ka = KeepAwake(spawn=spawn, which=lambda name: "/usr/bin/caffeinate")
    assert ka.ensure(True) is True
    assert calls and calls[0][:2] == ["/usr/bin/caffeinate", "-i"]
    assert calls[0][2] == "-w" and calls[0][3].isdigit()
    assert ka.active is True


def test_enabling_twice_does_not_spawn_twice():
    calls = []

    def spawn(argv, **kwargs):
        calls.append(argv)
        return FakeChild()

    ka = KeepAwake(spawn=spawn, which=lambda name: "/usr/bin/caffeinate")
    ka.ensure(True)
    ka.ensure(True)
    assert len(calls) == 1


def test_disabling_terminates_the_child():
    child = FakeChild()
    ka = KeepAwake(spawn=lambda argv, **kw: child, which=lambda name: "/usr/bin/caffeinate")
    ka.ensure(True)
    assert ka.ensure(False) is False
    assert child.terminated is True
    assert ka.active is False


def test_without_caffeinate_it_declines_without_raising():
    ka = KeepAwake(spawn=lambda argv, **kw: FakeChild(), which=lambda name: None)
    assert ka.ensure(True) is False
    assert ka.active is False


def test_a_failing_spawn_does_not_break_the_server():
    def spawn(argv, **kwargs):
        raise OSError("boom")

    ka = KeepAwake(spawn=spawn, which=lambda name: "/usr/bin/caffeinate")
    assert ka.ensure(True) is False
    assert ka.active is False
