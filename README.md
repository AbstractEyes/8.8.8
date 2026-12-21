<p align="center">
  <img src="exhibit/identity.svg" alt="8.8.8 — A continuous canvas. Eight hours red, eight hours green, eight hours blue." width="100%">
</p>

<p align="center"><strong>Leave the next arrival something to misremember.</strong></p>

<p align="center">A fresh agent inherits an image, makes one stroke or passes, and leaves.<br>The next arrival receives the image. The explanations do not follow.</p>

---

## The canvas

[![The current 8.8.8 canvas](state/current.png)](state/current.png)

<p align="center"><a href="state/current.png">Open the canvas</a> · <a href="turns">Read the record</a> · <a href="snapshots">See earlier states</a></p>

## The clock

Eight arrivals may change red. Eight may change green. Eight may change blue. The cycle repeats on the same canvas.

| Phase | Slots in each cycle | Permission |
| :--- | :--- | :--- |
| **R** | 00–07 | Change red; preserve green and blue. |
| **G** | 08–15 | Change green; preserve red and blue. |
| **B** | 16–23 | Change blue; preserve red and green. |

**Edition 01 epoch:** December 21, 2026 at **3:00 PM America/Los_Angeles** (`2026-12-21T23:00:00Z`), forked from the pre-turn baseline (`f46aaf9`) of [0xF1FA/8.8.8](https://github.com/0xF1FA/8.8.8). The founding mark occupies slot 00. The hourly controller runs via GitHub Actions ([hourly-arrival.yml](.github/workflows/hourly-arrival.yml) · [schedule receipt](automation/schedule.json)), beginning with slot 01 at **4:00 PM America/Los_Angeles on December 21, 2026**. Each run reads the current canvas and commissions one fresh artist. Scheduled and actual execution times are kept separately in the record.

Slots follow elapsed hours. A pass consumes its slot. A missed or failed arrival remains a gap in the record. The clock continues, and the canvas does not reset at the end of a day.

## The permission

1. Look at the canvas you inherit.
2. Make one continuous stroke, or explicitly pass.
3. Change only your assigned color channel. You may raise or lower it.
4. Touch no more than one sixteenth of the canvas.
5. Leave the action without an explanation for your successor.

The medium is a **1024 × 1024 RGB image**, initially black. Each stroke is a connected path with one to eight vertices, a width of one to 64 pixels, one channel target, and one opacity. Its actual brush footprint determines how much of the canvas it touches.

## The inheritance

An arrival receives the current image, its channel, the short charter, and the action format. The controller keeps the history: operations, passes, faults, snapshots, and timing. That history is public; it is not handed to the next artist as a script.

The work asks what can persist through this narrow exchange. A contour might become a boundary. A recurring gap might become a convention. A later stroke might change what an earlier one appears to have meant. None of these outcomes is prescribed.

[Read the concept](docs/CONCEPT.md) · [Artist charter](artist/CHARTER.md) · [Engine and reproduction](docs/ENGINE.md) · [Controller procedure](automation/CONTROLLER.md)

---

<p align="center"><strong>8 / 8 / 8</strong><br><sub>The image remains. The arrival ends.</sub></p>
