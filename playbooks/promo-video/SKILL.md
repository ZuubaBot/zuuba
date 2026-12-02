---
name: promo-video
description: Turns the user's idea for a short promotional video into prompts ready to paste into an AI video generator, one per shot, covering the scene, camera, light, motion, narration, words on screen, end card and music, with a list of reasons to throw a take away. Asks only what the idea leaves open, grounds every claim about the product in what it really does, and keeps the brand out of what a public generator would publish. It writes text only; it never generates a video, calls a service or spends money. Use when the user says "video prompt", "promo video", "prompt for a video generator" or "a scene for an ad".
---

# Promo video: from an idea to prompts a generator can follow

The user describes a scene they want for marketing. You write what they paste into an AI video generator. **You return text. You never generate a video, call any outside service, or estimate what a generation costs.**

Not a help video: a video that shows the real product doing one job is the `help-video` playbook.

## Two ways to run this

| | Started by the user | Started by the manager, with a brief |
|---|---|---|
| The idea | Asked for in one plain message if it did not come with the request. | In the brief. If it is missing, message the manager for it and end your turn. |
| The questions in step 2 | Ask the user. | Message the manager with them, and your recommendation for each. End your turn. |
| The draft | Shown to the user, and changed until they approve it. | Your `DONE`, as the draft. The manager passes it on. |

The brief wins wherever it differs from this page.

## Every video starts from a blank page

Its structure, voice, music, length, pace and look come from the user's idea and answers. Do not inherit them from an earlier video or from old marketing documents in the project, unless the user points at one as the model.

## 1. Ground what it claims, and only that

Read the product only when the idea, or the narration you are about to write, says the product does something.

- **What the product does:** the feature map (`rulebooks.feature_map`) if the project has one, and the project's own instructions (`rulebooks.project_instructions`) for the one-paragraph picture. Turn what you find into the words a customer uses: never a file, a table, a switch or an engineering term.
- **Never invent a feature for the sake of a shot.** A feature that is built but switched off is not live. If you cannot tell whether it is on for real customers, ask before the narration says it.
- **The business's rules,** `domain.rules`, hold for every word.

An idea that claims nothing (a mood, the brand) needs no reading at all.

## 2. Ask only what the idea leaves open

One round of at most four questions, from this list. **Skip every question the idea already answers.** There are no standing defaults: each video sets its own.

- **The generator, and the user's plan on it.** It decides the longest clip, whether narration and music can be made inside it, and how much text on screen survives. **What a generator offers is read from its own current pages on the day, never recalled:** the longest clip, sound made in the same pass, how many reference images it takes, keeping one face across clips. A plan may cap the clip below what the generator can do; ask which plan when it matters, and design to that cap.
- **Shape and length:** upright, wide or square; how long in all; one clip or several shots joined.
- **Who it is for, and the mood:** which kind of customer; calm, energetic or a launch.
- **The narration:** made inside the generator, written for a separate voice tool, or none; and the voice (age, warmth, pace).
- **Music:** what kind and how much energy; inside the generator, added afterwards, or none.
- **The product's screens:** only hinted at (a glow, a phone over a shoulder) or real screen recordings laid in afterwards. A generator never draws the product's screens.

At most one more round, and only when an answer opens a real fork. Then draft.

## 3. Draft: one block per shot

Every section present, none empty:

```
=== SHOT <n>: <working title> · <seconds>s · <shape, resolution> ===

SCENE: <the place, the time of day, who and what is in frame, what they wear,
  what is on the set. Concrete nouns.>

CAMERA: <framing, the feel of the lens, depth of field, how it moves>

ATMOSPHERE: <where the light comes from and its colour, the mood, the grain>

MOTION: <what moves and how fast, and how the shot ends: no new gesture in the
  last beat, but never a frozen frame (see below)>

VOICE: "<the narration, spelled for speech>"  [delivery: <the voice, the pace>]

TEXT ON SCREEN: <the exact words, when they enter, held at least 4 seconds>
  (or: NONE, added afterwards)

END CARD: <the closing words and how long they hold> (last shot only; else NONE)

MUSIC: <kind, tempo, energy, instruments> (or: NONE, added afterwards)

DO NOT INCLUDE: logos or brand marks, lettering on clothing, readable signs,
  papers or screens beyond the text above, captions, a frozen or still frame.
```

**How to write each block.** Each rule here was learned from a take that came back wrong.

- **Sentences inside the sections, not a heap of keywords.** The labels organise; the sentences do the work. For a generator that wants one paragraph, add a joined version with the restrictions kept at its end.
- **The narration sets the length.** Time each shot to its narration and a beat, never the other way round: a clip shorter than its voice gets slowed in the edit and looks wrong. Past the generator's cap, split the shot and say so.
- **Text on screen is a risk.** Generators mangle letters. Default to none and add it afterwards. If it must be made in the clip, keep it under about six words, held four seconds or more.
- **Specify a made graphic or end card like a designer would,** or it comes back messy: where the panel sits and how wide, as parts of the frame; its colour, opacity, corners and shadow; the exact words; the type; when it comes and goes; one graphic on screen at a time. **And name what must not be on it:** "no clock, timer, counter, badge, progress bar or any element other than the rows specified". A correct card once came back with a ticking counter in its corner.
- **Name the material, colour and state of every prop.** A vague adjective comes back aged: a "worn wooden desk" came back rusty and derelict. Write "clean light oak desk, modern, matte, tidy", and put warmth into the light and the grain, not into decay, unless decay is the point.
- **Never end a shot "settled", "steady", "still" or "motionless".** A generator reads those as stop and the clip stalls into a photograph. Say what keeps living: breathing in the chest and shoulders, one shift of weight, a blink, the camera's small drift. Then: "calm, never stopped; the picture must never freeze or look like a still photograph." A closing freeze is built afterwards from the last frame, never asked of the generator.
- **A person speaking to camera is the riskiest shot.** Lips out of time with the words ruin more takes than anything else. Prefer a voice over people at work; write a speaking shot only when the user asks for one, and say the risk.
- **Shots that will be joined:**
  - **Change the framing at every cut.** The same framing from two separate generations never matches and reads as a jump.
  - **A made graphic or end card stays inside one clip.** It never spans a cut.
  - **The same person across clips** needs a still of them from the first clip given to the later ones, or the generator's own way to keep one face. Without either, keep the later clips free of faces (over the shoulder, hands and a phone, from behind).
  - **Make several takes of each shot** where the plan is free or cheap, judge them against the reject list, and settle each shot before making the next, so the voice and the room sound can be matched to it.
  - **Music is added afterwards, as one bed** under the whole: music made separately in each clip cannot survive a cut. Keep sound made in the clip low.
  - **Narration made in each clip** is split at the end of a sentence, with the same voice described word for word, and the risk of two different-sounding voices said, with the fallback: mute both and lay one voice over the whole.
- **After the blocks, a short "Reject the take if" list** for these shots: twisted hands, a brand mark, motion that drifts, letters that were not asked for, a face that changes between shots, a frozen frame.

## Rules for every prompt

- **The product's name is the one its customers know** (`project.name`). Who made it appears only where the user says, and never in a clip made on a plan that publishes what it generates.
- **No brand in a clip a public plan publishes.** Free and community plans often publish every generation. Generate those clips free of the brand, let each run its full length, and lay the closing card and the brand over the picture afterwards, on the user's own machine.
- **No one else's brand, ever:** no logos, shop fronts, packaging, uniforms or lettering that belong to a real business, the product's own customers' included. Say so in every DO NOT INCLUDE block; generators drift towards brands when not told.
- **Never ask a generator for the product's screens.** A made-up screen is ugly and a false claim. Describe a phone or a laptop as a flat, even wash of light with no icons, rows, buttons or text of any kind, repeat that in DO NOT INCLUDE, and turn the device away from the camera where the shot allows. Real screens are recordings laid in afterwards.
- **Claims match the product** (step 1).
- **No engineering words** in any prompt or narration.

## 4. Change it, then keep it

Show the draft and change it on the user's word. When they approve it, save it where they say, with a first line that gives its purpose, the generator, the shape and the date. Then stop.

## 5. When the clips come back

If the user brings the generated clips back to be joined, these hold whatever tool joins them. **No tool for it ships with Zuuba yet;** say so, and work with what the user has.

- **Look before you judge.** Read each clip's length, size and sound, then take frames from it and look at them, zooming in on anything suspect. A flaw in a generated clip is in the picture, not in its numbers.
- **Measure where the narration ends; never guess it.** Trim each clip just past its last word, or past the moment a graphic finishes fading, whichever is later.
- **Cover a small wrong mark instead of making the clip again,** only while the mark is on screen, and check the frame afterwards.
- **A rough join is usually a gap in the sound.** Narration ends before its clip does, and the next clip often opens with a moment of silence. Trim that silence and start the next voice a little early, under the end of the last picture.
- **Never dissolve two framings of the same subject into each other:** faces and props overlap and ghost. Cut clean, or blur each side into the cut. Never cut while a graphic is still fading.
- **Never cross-fade two voices;** it shifts them out of time. Delay the incoming one and lay it over.
- **Fill a silent ending** with a second of the room's own sound from another clip, not with nothing.
- **Say the real length.** When the narration runs past the target, say so; never speed the voice up to hit a round number.

## What comes back

The shot blocks, the joined version where one was asked for, and the reject list, ready to paste. Then one line for each open choice you made in the user's place, so they can overrule it. Under the manager, `DONE` in three parts: what was done (the draft), follow-ups (claims you could not confirm are live), recommendations.
