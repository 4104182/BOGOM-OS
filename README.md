<a href="https://bogomspb.github.io/BOGOM-OS/">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/cover.png">
    <img width="100%" src="docs/assets/cover.gif" alt="BOGOM OS · A particle core becomes a robot dog, a robotic arm, a humanoid and an android avatar">
  </picture>
</a>

<p align="center"><a href="https://bogomspb.github.io/BOGOM-OS/#lab"><strong>View experiment</strong></a> · <a href="https://github.com/BogomSPB/BOGOM-OS/releases/download/v2.1.0-alpha.3/BOGOM-OS-2.1.0-alpha.3.zip">Download alpha.3</a> · <a href="#run-the-offline-check">Run</a> · <a href="https://bogomspb.github.io/BOGOM-OS/#support">Support</a> · <a href="README.ru.md">Русский</a></p>

## One core. Many bodies.

**BOGOM OS** is an open-source AI system for robots and virtual avatars. We study what the core can reuse when it switches bodies and what it needs to check again. The current alpha tests these ideas in simulation.

### When does the core have enough evidence to decide?

Three virtual grippers test the same three samples. Before the tests, the core predicts how much each sample will compress and move sideways under load. It then checks those predictions against two sets of measurements from each gripper.

| Quantity | Result in the alpha.3 simulation |
| --- | --- |
| Compression | **Sample 3 selected.** It compressed the least in all six checks. |
| Sideways displacement | **Decision deferred.** The difference between samples 2 and 3 was less than 0.0003 mm in every check. The decision rule requires a difference greater than 0.010 mm. |

[**Compare predictions with measurements**](https://bogomspb.github.io/BOGOM-OS/#lab) · [Download the data](docs/lab/alpha3.json) · [Inspect the decision rule](https://github.com/BogomSPB/BOGOM-OS/blob/v2.1.0-alpha.3/BOGOM-INTELLIGENCE/comparison_cycle.py)

The site replays one simulated scene. This experiment did not test skill transfer to a physical robot.

## Run the offline check

[**Download BOGOM OS 2.1.0-alpha.3.zip**](https://github.com/BogomSPB/BOGOM-OS/releases/download/v2.1.0-alpha.3/BOGOM-OS-2.1.0-alpha.3.zip) · [Release notes and checksums](https://github.com/BogomSPB/BOGOM-OS/releases/tag/v2.1.0-alpha.3) · [Development branch](https://github.com/BogomSPB/BOGOM-OS/tree/main)

The alpha runs on a host operating system with physical actuation disabled. Use **macOS or Linux with CPython 3.12**. Extract the release ZIP and open the `BOGOM-OS` directory containing `versions.json` in your terminal. The checks run on the CPU without a network connection, an account or API keys.

```sh
python3 -I -B tools/check.py
```

The last line should read `BOGOM OS 2.1.0-alpha.3 OK 2`. The script checks whether the core recovers a saved result after restarting, then runs a sequence of turns in simulation. The `2` counts the turns confirmed before the device changed. The third command stayed in the queue.

[Report your result or an error in issue #1](https://github.com/BogomSPB/BOGOM-OS/issues/1). Include the release, OS, CPU architecture, Python version and final output line. If the check failed, identify the step. Remove usernames and personal file paths.

### Reproduce the comparison

Run both commands from the same directory. Each command trains a model from scratch in a temporary directory. Both runs use the same samples and gripper models.

```sh
python3 -IB tools/compare_samples.py --count 3 --criterion compression
python3 -IB tools/compare_samples.py --count 3 --criterion shift
```

The first JSON report should contain `status = verified` and `choice = 2`. Sample indices start at zero, so this means the third sample. The second report should contain `status = defer`, `choice = null` and `reason = uncertain`. Each command reopens its journal, checks the saved result and removes temporary data.

[CORE guide](CORE.md) · [Changelog](CHANGELOG.md)

## Research and collaboration

- **Reproducibility.** [Repeat both comparisons](https://github.com/BogomSPB/BOGOM-OS/issues/1) on another machine. If your results differ, include the command options and the values of `status`, `choice` and `reason`.
- **Robotics.** [Propose a robot arm for simulation](https://github.com/BogomSPB/BOGOM-OS/issues/14). Link to a public specification with the joint count, units and motion limits.
- **Memory.** [Design a test](https://github.com/BogomSPB/BOGOM-OS/issues/20) that would detect whether one device’s history affects predictions for another after a restart. Use synthetic data.

## Get involved

[Find a first issue](https://github.com/BogomSPB/BOGOM-OS/contribute) · [Suggest a device to simulate](https://github.com/BogomSPB/BOGOM-OS/discussions/18) · [Contribution guide](CONTRIBUTING.md)

Contributions are welcome in English and Russian. Base changes on `main`. Include the release tag or commit in test reports.

## Support the project

Donations help fund development of the open-source core, API access and equipment for training and testing.

[Lava.top · USD / EUR](https://app.lava.top/bogom) · [CloudTips · RUB / SBP](https://pay.cloudtips.ru/p/df4be532) · [Donate crypto](https://bogomspb.github.io/BOGOM-OS/crypto/) · BTC, USDT, USDC, ETH, SOL, TRX and RLUSD

Labs and companies can [propose a joint experiment](mailto:bogom@vk.com?subject=BOGOM%20OS%20-%20Gripper%20replication), [offer GPU time or hardware](mailto:bogom@vk.com?subject=BOGOM%20OS%20-%20GPU%20or%20hardware) or [fund a series of tests](mailto:bogom@vk.com?subject=BOGOM%20OS%20-%20Sponsor%20a%20test%20series).

## Inside CORE

The following tests use the `main` branch.

**[Switching devices](https://bogomspb.github.io/BOGOM-OS/#experiment).** In the control run, the core completes three commands. If the virtual device changes after the second command, the connector stops the queue. A separate test sends the third command directly to the new device and verifies that [BOGOM CORE](BOGOM-CORE) rejects it.

**[Memory after a restart](BOGOM-INTELLIGENCE/README.md#restart-check).** One process reads 1,101 synthetic frames and saves the model state. A second process loads it from disk. In the [restart test](tools/learning_demo.py), the state and all eight probe predictions matched.

**[Motion accuracy](https://bogomspb.github.io/BOGOM-OS/#motion).** After 480 training frames, mean endpoint error on a separate segment of the trajectory fell by a factor of 6.8 for the bird model and 11.2 for the wolf model. Feedback was active in every run. [Reproducing the motion test](tools/behavior) requires macOS 14 or later and Xcode Command Line Tools.

[![Mean endpoint error across all segments after each training stage](docs/assets/motor-error.png)](https://bogomspb.github.io/BOGOM-OS/#motion)

## The desktop as a virtual body

The macOS app displays a virtual model whose shape can be changed with text commands. Text3D assembles geometry from a library of parts. MOTION controls the joints of models with a defined skeleton. Other shapes use simplified motion.

[Desktop commands](BOGOM-APP/README.md) · [Example geometry](docs/assets/text3d.png) · [Text3D checks](BOGOM-INTELLIGENCE/TEXT3D.md) · [Desktop tests](tests/test_desktop_forms.py)

[14 modules](versions.json) · [Desktop](BOGOM-APP/presence-macos) · [Text3D](BOGOM-INTELLIGENCE/gpu/text3d) · [BOGOM MOTION](BOGOM-MOTION) · [BOGOM INTELLIGENCE](BOGOM-INTELLIGENCE)

## Build and test

See the [CORE guide](CORE.md#test-and-rebuild) for the test suites and desktop build. Local learning tests require C++17. The desktop requires macOS 14+, Metal and Xcode Command Line Tools.

## Verify the download

The `main` ZIP tracks development and changes with each commit. For a signed release, select a version on [Releases](https://github.com/BogomSPB/BOGOM-OS/releases) and download its named ZIP and `SHA256SUMS`. Run `shasum -a 256 -c SHA256SUMS` in that directory. Check that the digest also matches the verified tag message. The release checksum applies only to that named ZIP.

---

**Andrey Kuznetsov (Bogom)**　·　[License](LICENSE)　·　[All issues](https://github.com/BogomSPB/BOGOM-OS/issues)

[Roadmap](ROADMAP.md) · [Discussions](https://github.com/BogomSPB/BOGOM-OS/discussions/18) · [CI](https://github.com/BogomSPB/BOGOM-OS/actions/workflows/check.yml) · [AGPL-3.0-only](LICENSE)
