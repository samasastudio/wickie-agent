# Fresnel Editorial Craft and Visual Storytelling Playbook

Use this reference during Compilation when drafting a new Wiki Page or refactoring a dense, log-like Wiki Page into a crisp visual explainer.

## 1. What Makes a Great Short Essay (Distilled Craft)

Great essays on *Works in Progress*, *Dev.to*, *Medium*, and illustrated visual explainers share four habits that prevent word salad:

1. **Start with a puzzle, never an abstract (*Works in Progress*):** Open with something surprising, concrete, or broken ("Why did the sound keep clicking when every meter said the stream was spotless?"). Assume your reader is smart and curious, not eager to decode academic throat-clearing.
2. **Tell the story of the turn (*Dev.to* and *Medium*):** Frame technical lessons as a tight journey: relatable friction -> tempting wrong guess -> turning point -> practical takeaway. Keep raw command transcripts and byte tables in the cited `[[Source]]` or a collapsed drawer so prose carries the mental model.
3. **Pace information like manga panels (Visual Storytelling):** Treat short 1-to-3-sentence paragraphs and blank lines as comic **gutters** that give the eye a beat to absorb one thought at a time. Place your strongest visual right at the **turn** like a splash panel, then let the ending land quietly with contrast.
4. **Keep low-friction visuals honest and uncluttered:** A clean diagram with 4 to 6 short boxes (2 to 6 words each) beats a sprawling 20-node chart or a 4-column wall-of-text table every time.

## 2. Before and After Examples

### Example A: Technical Debugging (Engineering Log -> Brief Visual Story)

**Before (Word Salad / Log Repeat):**
> # Virtualized Audio Clock Alignment and Signal-Chain Bisection
> Steady, rhythmic clicking in virtualized Linux audio (specifically `client -> decoder -> mixer -> virtual-driver -> host`) mirrors a classic studio hardware failure: a word-clock sample-rate mismatch combined with fractional buffer truncation (`1102.5` frames truncated to `1102`) at the virtualization boundary, rather than a bad stream or decoder.

**After (Conversational Story + Visual Turn + Folded Spec Drawer):**
> # Why Virtualized Audio Clicks Even When the Stream Is Clean
>
> Steady clicking during playback inside a Linux VM looks like a flaky network stream or an undersized player cache. In [[sample-audio-source|our debugging session]], both the player and the software mixer turned out completely spotless.
>
> The real culprit sat one layer lower, at the handoff between the VM and the host. Just like two studio decks running on mismatched word clocks, the guest was slicing `44.1 kHz` audio into `25 ms` chunks that did not divide into whole frames (`1102.5` frames, rounded down to `1102`) while feeding a `48 kHz` host. Every quarter-tenth of a second, the seam hiccuped.
>
> ```mermaid
> flowchart LR
>     S["Stream & Player"] -->|Clean| M["Software Mixer"]
>     M -->|44.1 kHz, 1102.5 fr| F["Virtual Sound Seam (Clicks)"]
>     F --> H["48 kHz Host"]
> ```
>
> Locking the mixer to `48 kHz` with `40 ms` chunks turns fractional leftovers into exact whole frames (`1920` per chunk), and the clicking vanishes instantly.
>
> > [!example]- Exact config and numbers
> > Full `daemon.conf` settings and capture metrics live in [[sample-audio-source]].
>
> **Rule of thumb:** When a rhythmic glitch survives a clean stream, tap the middle of the pipe before tweaking the app at the top.

### Example B: Cross-Topic Synthesis (Academic Jargon -> Plain Mental Model)

**Before (Nominalized Soup):**
> # Inspecting Abstraction Seams and Empirical Verification
> A single engineering discipline recurs across all technical Sources: convenient top-of-stack abstractions hide boundary defects until you tap the chain mid-stream, bypass opaque wrappers, and verify raw artifacts empirically.

**After (Concrete Hook + Tight 3-Column Contrast):**
> # Don't Trust the Preview: Check the Middle of the Pipe
>
> Modern tools wrap messy machinery in polite previews: a thumbnail in chat, a green progress bar, a clean status badge. Those summaries feel reassuring right up until they hide the exact bug you are hunting.
>
> Across three different debugging sessions, the fix only showed up once we stopped tweaking top-level flags and measured the raw output at the boundary:
>
> | What Looked Fine | What We Actually Checked | What Was Really Broken |
> | :--- | :--- | :--- |
> | Clean player cache | Raw mixer output | Fractional frames at the VM audio seam |
> | Crisp chat thumbnail | 1:1 native pixel crop | Wrapper silently capped output at 1K |
> | Gut feel on prompts | Shuffled blind side-by-side | Text specs matched heavy image pools |
>
> **Habit to keep:** Whenever a polish tweak stops working, skip the wrapper and inspect one raw artifact directly.

### Example C: Narrative or Creative Analysis (Dry Thesis -> Conversational Contrast)

**Before (Film-Theory Abstract):**
> # Conceptual Rigor Versus Character Continuity
> Some endings satisfy readers by honoring the rulebook and trophies accumulated along the way; others liquidate the premise itself to execute the work's central thesis. Reader friction largely stems from mismatched genre contracts.

**After (Vivid Opening + Clean Fork Visual):**
> # When a Story Has to Kill Its Own Premise
>
> Most long-running stories end by letting the hero keep their scars, their powers, and their trophy shelf. A rarer kind of ending decides the superpower itself was the trap, and deletes it on the final page.
>
> That split explains why fans argue so fiercely over endings that wipe the slate clean:
>
> ```mermaid
> flowchart TD
>     E["Final Arc"] --> A["Rulebook Payoff"]
>     E --> B["Premise Reset"]
>     A --> A1["Hero keeps powers and trophies"]
>     B --> B1["Power is erased to free the hero"]
> ```
>
> When the premise is the crutch keeping the protagonist hollow, letting them keep it breaks the point of the story. The cost is brutal, though: erasing the power also erases the hard-won found family built around it.

## 3. Visual Panel Recipes for Obsidian

### Recipe A: Short-Label Mermaid Diagram
- Prefer `flowchart LR`, `flowchart TD`, `sequenceDiagram`, or `stateDiagram-v2`.
- Keep node text to **2 to 6 words**. Put longer explanations in the surrounding 2-sentence beat, never inside the box.
- Avoid special characters or unquoted parentheses inside node labels; wrap labels in double quotes (`A["Clean Mixer Output"]`).

### Recipe B: Clean Editorial SVG Schematic (`wiki/assets/<slug>.svg`)
Use an inline SVG file in `wiki/assets/` (embedded with `![[wiki/assets/<slug>.svg]]`) when a two-panel Before/After card, stack cut-away, or 3-panel visual beat strip explains the idea better than boxes and arrows:

- **Canvas:** Always draw an explicit rounded outer card (`fill="#F7F4EE" stroke="#D8D1C5"`) so the diagram stays crisp and readable in BOTH Obsidian Light and Dark themes.
- **Typography:** Clean sans-serif (`font-family="system-ui, -apple-system, sans-serif"`), clear title (`20px` bold `#1C232B`), short panel labels (`13px` `#2C3540`), short captions (`11px` `#525D6A`).
- **Color discipline:** Neutral paper (`#F7F4EE`) + white inner cards (`#FFFFFF`) + at most 2 semantic accents (`#C0392B` red for broken/before, `#1E7E5A` green for fixed/after, `#B86B11` amber for highlight/tension).
- **Layout safety:** Use explicit `viewBox="0 0 960 420"` (or similar 2:1 / 16:9 ratio), generous inner padding (`>= 24px`), and short centered labels so text never clips or overlaps.

### Recipe C: Collapsed Technical Drawer
Keep commands, JSON snippets, or full benchmark tables out of the main reading rhythm with a folded callout (note the trailing `-`):

```markdown
> [!example]- Exact config and measurements
> Put copy-paste commands, flags, or full benchmark tables here so the main essay stays light and scannable.
```

## 4. Five-Point Self-Edit Checklist Before Saving

1. **Headline test:** Would a curious human actually want to click this H1 title?
2. **One-breath test:** Read the opening paragraph mentally; if you trip over jargon, parentheticals, or backticks, split it and translate it.
3. **Log-vs-Story test:** Did you leave raw logs and exhaustive specs in `[[Source]]` (or a collapsed `> [!example]-` drawer) instead of repeating them in main prose?
4. **Visual beat test:** Does this Wiki Page include at least one clean visual anchor right at the turning point, with short readable labels?
5. **Gutter and lint test:** Is main prose roughly 250 to 550 words in 1-to-3-sentence paragraphs, with zero em-dashes, double-quoted YAML `[[wikilinks]]`, and zero stray `#word` tags?
