<a href="https://bogomspb.github.io/BOGOM-OS/">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/cover.png">
    <img width="100%" src="docs/assets/cover.gif" alt="BOGOM OS · A particle core becomes a robot dog, a robotic arm, a humanoid and an android avatar">
  </picture>
</a>

<p align="center"><a href="https://bogomspb.github.io/BOGOM-OS/#lab"><strong>Explore the lab</strong></a> · <a href="https://github.com/BogomSPB/BOGOM-OS/releases/download/v2.1.0-alpha.3/BOGOM-OS-2.1.0-alpha.3.zip">Download alpha.3</a> · <a href="#run-the-offline-check">Run</a> · <a href="https://bogomspb.github.io/BOGOM-OS/#support">Support</a> · <a href="README.ru.md">Русский</a></p>

## One core. Many bodies.

**BOGOM OS** is an open-source AI system that learns from simulated interactions on your computer. We’re exploring which skills an AI can carry from one body to another and when it needs fresh evidence.

**Three samples. Three virtual grippers.** The core records a prediction before taking control measurements. Change the question and it may hold off on choosing.

| What do we ask? | What happened in alpha.3? |
| --- | --- |
| Which sample compresses least under load? | All three grippers confirmed **sample 3**. |
| Which of the same samples shifts least sideways? | Samples 2 and 3 moved by almost the same amount. **Decision deferred.** |

[**Inspect the predictions and measurements**](https://bogomspb.github.io/BOGOM-OS/#lab) · [Watch the core switch bodies](https://bogomspb.github.io/BOGOM-OS/#experiment)

Both are recorded simulations. The developer alpha runs on a host OS. Physical actuation is disabled.

## Run the offline check

[**Download BOGOM OS 2.1.0-alpha.3.zip**](https://github.com/BogomSPB/BOGOM-OS/releases/download/v2.1.0-alpha.3/BOGOM-OS-2.1.0-alpha.3.zip) · [Release notes and checksums](https://github.com/BogomSPB/BOGOM-OS/releases/tag/v2.1.0-alpha.3) · [Development branch](https://github.com/BogomSPB/BOGOM-OS/tree/main)

On **macOS or Linux with CPython 3.12**, extract the named ZIP and open the `BOGOM-OS` folder containing `versions.json` in your terminal. These examples run on the CPU without an account, API key or network connection.

```sh
python3 -I -B tools/check.py
```

Expected final line — `BOGOM OS 2.1.0-alpha.3 OK 2`. The core restores a saved result after a restart. In the virtual room, it confirms two turns. The body then changes and the third command stays in the queue.

**[Report your run in issue #1](https://github.com/BogomSPB/BOGOM-OS/issues/1)** with the release, OS, CPU architecture, Python version and final line. If it failed, a short description of the step helps. Remove names and personal paths.

### Which sample compresses the least?

Run the two questions separately. Each starts from an empty temporary journal and learns from scratch. The three virtual samples and grippers stay the same.

```sh
python3 -IB tools/compare_samples.py --count 3 --criterion compression
python3 -IB tools/compare_samples.py --count 3 --criterion shift
```

In our [recorded run](https://bogomspb.github.io/BOGOM-OS/#lab), the first JSON report gives `verified` with `choice = 2` (the third sample, counting from zero). The second gives `defer`, `choice = null` and `reason = uncertain`. Each command reopens the journal to verify the result, then removes the temporary data.

[CORE guide](CORE.md) · [Replay data](docs/lab/alpha3.json) · [Decision rule](https://github.com/BogomSPB/BOGOM-OS/blob/v2.1.0-alpha.3/BOGOM-INTELLIGENCE/comparison_cycle.py) · [Changelog](CHANGELOG.md)

## Research and collaboration

- **Labs** — [repeat the comparison](https://github.com/BogomSPB/BOGOM-OS/issues/1) on another machine. Please share both outcomes, including a different result.
- **Robotics teams** — [propose a simulated arm](https://github.com/BogomSPB/BOGOM-OS/issues/14) with public joint specifications, units and limits. Keep physical actuators disconnected.
- **Researchers** — [test whether two bodies keep their histories separate](https://github.com/BogomSPB/BOGOM-OS/issues/20) after a restart. Use synthetic data.

## Get involved

[Pick a first issue](https://github.com/BogomSPB/BOGOM-OS/contribute) · [Suggest a body](https://github.com/BogomSPB/BOGOM-OS/discussions/18) · [Contribution guide](CONTRIBUTING.md)

English and Russian are welcome. For code changes, work from `main`. For a result that others can reproduce, include the release tag or commit you ran.

## Support the project

Donations help fund BOGOM OS development, training and testing equipment, and API access.

- [Lava.top · USD / EUR](https://app.lava.top/bogom) · [CloudTips · RUB / SBP](https://pay.cloudtips.ru/p/df4be532)
- [Give crypto](https://bogomspb.github.io/BOGOM-OS/crypto/) · BTC · USDT · USDC · ETH · SOL · TRX · RLUSD
- [Offer GPU time or hardware](mailto:bogom@vk.com?subject=BOGOM%20OS%20-%20GPU%20or%20hardware)
- [Sponsor a test series](mailto:bogom@vk.com?subject=BOGOM%20OS%20-%20Sponsor%20a%20test%20series) or [discuss a joint experiment](mailto:bogom@vk.com?subject=BOGOM%20OS%20-%20Gripper%20replication) with Andrey. A useful starting point is testing the same samples with another simulated gripper.

## Inside CORE

**Why does the avatar turn right while the vacuum stays put?** [Compare steps 4 and 7](https://bogomspb.github.io/BOGOM-OS/#experiment). The vacuum has no access to the avatar’s room, so the core rejects the same turn. Each body keeps its own history locally.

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
