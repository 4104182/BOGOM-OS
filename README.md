<a href="https://bogomspb.github.io/BOGOM-OS/">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/cover.png">
    <img width="100%" src="docs/assets/cover.gif" alt="BOGOM OS · A particle core becomes a robot dog, a robotic arm, a humanoid and an android avatar">
  </picture>
</a>

<p align="center"><a href="https://bogomspb.github.io/BOGOM-OS/#experiment">Demo</a> · <a href="#run-the-offline-check">Run</a> · <a href="https://bogomspb.github.io/BOGOM-OS/#support">Support</a> · <a href="README.ru.md">Русский</a></p>

## One core. Many bodies.

**BOGOM OS** is an open-source AI system. Our goal is for one core to control different bodies and carry what it learns from one body to the next.

In the developer alpha, you can switch between virtual bodies. The core checks which commands are available after each switch and stores each body’s experience separately on the device. Physical robot control is planned.

**Why does the avatar turn right while the simulated vacuum stays put?** [Compare steps 4 and 7 in the recorded experiment](https://bogomspb.github.io/BOGOM-OS/#experiment). Both receive the same command. The vacuum has no access to the avatar’s room, so the core rejects the turn.

## Run the offline check

**2.1.0-alpha.3 · Development build**

[Download the current `main` ZIP](https://github.com/BogomSPB/BOGOM-OS/archive/refs/heads/main.zip) · [Published releases](https://github.com/BogomSPB/BOGOM-OS/releases)

On macOS or Linux with CPython 3.12, extract the `main` ZIP, open the folder containing `versions.json` in a terminal and run this command.

```sh
python3 -I -B tools/check.py
```

```text
BOGOM OS 2.1.0-alpha.3 OK 2
```

The final number counts confirmed turns in a virtual room. After the second turn the body changes, so the third command stays in the queue. The check also restores a saved result after a restart. It runs offline without an account.

[Share your result in issue #1](https://github.com/BogomSPB/BOGOM-OS/issues/1). Include your OS, CPU architecture, Python version and the last line of output. Remove names and personal paths from any errors.

The [recorded demo](tools/behavior) also shows what happens when the new body receives the third command.

### Which sample compresses the least?

Run a complete comparison on three virtual samples. BOGOM INTELLIGENCE learns on the CPU, makes a prediction and checks it against simulated measurements.

```sh
python3 -IB tools/compare_samples.py --count 3 --criterion compression
```

The JSON report gives a zero-based `choice` when the result is verified. If the evidence is insufficient, `choice` is `null` and `reason` explains why. Each run uses a temporary journal and leaves your own experience untouched.

[CORE guide](CORE.md) · [Changelog](CHANGELOG.md)

## Get involved

- [Suggest the next body](https://github.com/BogomSPB/BOGOM-OS/discussions/18). Which observation would it need, and which action should stop during the switch?
- [Pick a first issue](https://github.com/BogomSPB/BOGOM-OS/contribute) or [check whether two bodies keep their histories separate](https://github.com/BogomSPB/BOGOM-OS/issues/20).
- [Describe a robotic arm’s joints and limits for the simulator](https://github.com/BogomSPB/BOGOM-OS/issues/14).
- [Read the contribution guide](CONTRIBUTING.md). English and Russian are welcome.

## Support the project

Donations fund API access, equipment for training and testing, and development of BOGOM OS.

- [Lava.top · USD / EUR](https://app.lava.top/bogom)
- [CloudTips · RUB / SBP](https://pay.cloudtips.ru/p/df4be532)
- [Offer GPU time or hardware](mailto:bogom@vk.com?subject=BOGOM%20OS%20%E2%80%94%20Support)

## Inside CORE

[BOGOM CORE](BOGOM-CORE) checks which actions the current body can perform. In [BOGOM INTELLIGENCE](BOGOM-INTELLIGENCE), we develop our own models. Our goal is to connect an object’s name and shape with the experience of handling it. For example, a robot could recognize a familiar cup and use feedback from a new gripper to adjust its grip.

**[What CORE remembers](BOGOM-INTELLIGENCE/README.md)** · Explore the architecture, read a two-sign event and compare eight predictions across a restart.

To reproduce the [motion experiments](tools/behavior), use `main` on macOS 14+ with Xcode Command Line Tools.

**[Motion calibration](https://bogomspb.github.io/BOGOM-OS/#motion)** · The controller estimates joint response and inertia for a prescribed trajectory. With feedback active in every trial, 480 training frames reduced mean endpoint error across the skeleton on a separate interval by a factor of 6.8 for the bird and 11.2 for the wolf. The chart shows the mean error after each training block.

[![Mean skeleton endpoint error at each training stage](docs/assets/motor-error.png)](https://bogomspb.github.io/BOGOM-OS/#motion)

## The desktop as a virtual body

![Three Text3D point clouds showing a winged robot, a castle and a rocket](docs/assets/text3d.png)

These projections show actual Text3D output. MOTION controls joints for supported shapes. INTELLIGENCE measures prediction errors and saves experience locally. Custom assemblies use simplified movements.

On `main`, try `Стань робопсом` (become a robot dog), then `Покажи манипулятор` (show a robotic arm). After 12 seconds the dog returns. Say `Останься` to keep the arm. [Desktop commands](BOGOM-APP/README.md) · [Run the tests](tests/test_desktop_forms.py)

[Five Text3D prompts and their part counts](BOGOM-INTELLIGENCE/TEXT3D.md)

[14 modules](versions.json) · [Desktop](BOGOM-APP/presence-macos) · [Text3D](BOGOM-INTELLIGENCE/gpu/text3d) · [BOGOM MOTION](BOGOM-MOTION) · [BOGOM INTELLIGENCE](BOGOM-INTELLIGENCE)

## Build and test

See the [CORE guide](CORE.md#test-and-rebuild) for the test suites and desktop build. Local learning tests require C++17. The desktop requires macOS 14+, Metal and Xcode Command Line Tools.

## Verify the download

The `main` ZIP tracks development and changes with each commit. For a signed release, select a version on [Releases](https://github.com/BogomSPB/BOGOM-OS/releases) and download its named ZIP and `SHA256SUMS`. Run `shasum -a 256 -c SHA256SUMS` in that directory. Check that the digest also matches the verified tag message. The release checksum applies only to that named ZIP.

---

**Andrey Kuznetsov (Bogom)**　·　[License](LICENSE)　·　[All issues](https://github.com/BogomSPB/BOGOM-OS/issues)

[Roadmap](ROADMAP.md) · [Discussions](https://github.com/BogomSPB/BOGOM-OS/discussions/18) · [CI](https://github.com/BogomSPB/BOGOM-OS/actions/workflows/check.yml) · [AGPL-3.0-only](LICENSE)
