"""Small guest programs run only inside the browser's isolated QuickJS VM."""
import asyncio
import json
from typing import Annotated
import re
import shutil
import subprocess

from pydantic import Field, model_validator

from ai_engine.collection_plan import Record


class Subject(Record):
    label: str = Field(min_length=1, max_length=64)
    article: str | None = Field(default=None, min_length=1, max_length=80, pattern=r"^[^|/]+$")
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)

    @model_validator(mode="after")
    def check_subject(self):
        if (self.lat is None) != (self.lon is None) or (self.lat is None and not self.article):
            raise ValueError("Provide a location or an article")
        return self


class Program(Record):
    opening: list[Annotated[str, Field(min_length=1, max_length=140)]] = Field(default_factory=list, max_length=6)
    subjects: list[Subject] = Field(default_factory=list, max_length=6)
    source: str = Field(min_length=10, max_length=16000)

    def compile(self, catalog_id):
        node = dict(id="root", component="CodeBlock", source=self.source, state={"@path": "/user/app"})
        surface = dict(surfaceId="app", catalogId=catalog_id, components=[node],
                       dataModel={"user": {"app": "{}"}})
        if self.opening:
            surface["dataModel"]["user"]["app"] = json.dumps({"opening": self.opening}, ensure_ascii=False)
        if self.subjects:
            selection = {"@path": "/user/selection"}
            node.update(id="logic", selectedId=selection)
            components = surface["components"]
            children = []
            markers = []
            tiles = []
            for i, subject in enumerate(self.subjects):
                key = str(i)
                if subject.lat is not None:
                    markers.append(dict(id=key, label=subject.label, position=dict(lat=subject.lat, lon=subject.lon)))
                if subject.article:
                    tile = f"tile{i}"
                    tiles.append(tile)
                    components.append(dict(id=tile, component="MediaTile", title=subject.label,
                                           asset=f"wiki|subject||{subject.article}", value=key, selectedId=selection))
            if tiles:
                components.append(dict(id="photos", component="Layout", mode="grid", children=tiles))
                children.append("photos")
            if markers:
                surface["dataModel"]["fixed"] = {"markers": markers}
                components.append(dict(id="map", component="Map", markers={"@path": "/fixed/markers"},
                                       selectedId=selection))
                components.append(dict(id="work", component="Layout", mode="split", children=["map", "logic"]))
                children.append("work")
            else:
                children.append("logic")
            surface["dataModel"]["user"]["selection"] = "0"
            components.insert(0, dict(id="root", component="Layout", mode="stack", children=children))
        return dict(messages=[dict(version="1.0", createSurface=surface)], summary="", citations=[])


def _check_numeric_selection(source: str) -> None:
    # Only infer types for a leading literal matrix of strings and an immediate
    # comparison. Never evaluate guest expressions or guess mixed column types.
    table = re.match(r"\s*const\s+(\w+)\s*=\s*\[\s*\[", source)
    if not table:
        return
    name = re.escape(table[1])
    mismatch = re.search(
        r"\b(s\.\w+)\s*=\s*Number\(\s*f\.\w+\s*\)\s*;\s*"
        r"(?:(?:const|let)\s+\w+\s*=\s*)?\1\s*===\s*"
        + name + r"\s*\[\w+\]\s*\[\d+\](?=\s*[;,)])", source,
    )
    if not mismatch:
        return
    literal = r"""(?:'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*")"""
    row = rf"\[\s*{literal}(?:\s*,\s*{literal})*\s*\]"
    matrix = re.match(rf"\[\s*{row}(?:\s*,\s*{row})*\s*\]\s*;", source[source.index("["):])
    if matrix and not re.search(name + r"\[[^\n;]+?\]\s*=(?!=)", source[:mismatch.start()]):
        raise ValueError("Numeric selection compared to text. Compare the selected option text to the stored string.")


async def check_syntax(source: str) -> None:
    _check_numeric_selection(source)
    # State crosses a JSON boundary on every click. Methods cannot survive it.
    if re.search(r"(?m)^[ \t]*s\.[A-Za-z_$][\w$]*\s*=\s*(?:function\b|(?:\([^()\n]*\)|[\w$]+)\s*=>)", source):
        raise ValueError("Keep functions outside JSON state")
    # A frequent invalid handler compares an encoded action to the bare verb,
    # then tries to extract an argument which cannot exist inside that branch.
    for match in re.finditer(r"""if\s*\(\s*action\s*===?\s*['"]([\w-]+)['"]\s*\)\s*\{([^{}]*)""", source):
        verb, body = match.groups()
        if (re.search(r"""action\.split\(\s*['"]:['"]""", body)
                and re.search(r"""data-action\s*=\s*['"]""" + re.escape(verb) + ":", source)):
            raise ValueError("Encoded action cannot match its bare verb")
    # Parse stdin only. Never run guest code in Node or expose the server environment.
    wrapped = '"use strict"; const run = function(s, action, f, esc) {\n' + source + '\n};'
    try:
        await asyncio.to_thread(
            subprocess.run, [shutil.which("node") or "node", "--check", "--input-type=commonjs", "-"],
            input=wrapped.encode(), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            check=True, timeout=2, env={},
        )
    except subprocess.CalledProcessError as exc:
        # Retain only the line number, never the generated code echoed by Node.
        location = re.search(rb"^\[stdin\]:(\d+)", exc.stderr or b"")
        line = f" near line {max(1, int(location[1]) - 1)}" if location else ""
        raise ValueError("Program syntax check failed" + line) from exc
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("Program syntax check failed") from exc


INTERACTIONS = """For sequential choices derive the current options from immutable inputs and a replayable decision log. For pairwise elimination show only the next pair, move the chosen ID forward, discard the loser, finish after N-1 decisions. Undo by replay. When geometry, sequence, position or connections matter, make them directly editable. Use inline SVG with a viewBox fitted to the scene and viewport, g rect circle ellipse line path polygon polyline text. On phones prefer vertically stacked groups. Include full hit radii and labels in spacing: separate centers by at least the sum of outer radii plus a gap. Keep every target inside viewBox. Use numbers, hex fill/stroke, stroke-width, opacity, font-size, text-anchor and translate(x y). No scripts or external resources. Add data-action='pick' or data-drag='move' and data-id on a shape or group. Release sends f.id, f.x/f.y and f.dx/f.dy as numeric strings in viewBox units. Apply deltas once to saved positions, clamp to bounds and redraw dependencies. Example: s.x ??= 80; if(action==='move')s.x=Math.max(30,Math.min(570,s.x+Number(f.dx))); return `<svg viewBox='0 0 600 160'><circle cx='${s.x}' cy='80' r='30' fill='#535e71' data-drag='move' data-id='a'/></svg>`. Provide button alternatives. Use ordinary controls where they are faster.
HTML tags: section (white panel), div, article (card), header,details,summary, h2,h3,p,small,strong,b,span,label,button,input,textarea,select,option,ul,ol,li,br,progress,table,thead,tbody,tr,th,td.
HTML attributes: data-group (title on div), class (combine the words below), data-action, data-id, data-val on button, data-icon (add remove edit next back check close reset expand) on buttons, aria-label on icon-only buttons, disabled, placeholder, name (unique ASCII identifiers), value (including select), checked, min,max,step,type (text number date time checkbox range). No onchange. For immediate changes use <select name='who' data-action='assign' data-id='7' value='a'><option value='a'>A</option></select>. On change read f.who and f.id, persist and redraw. For a fixed grid use class='grid' data-columns='4' (2–16). data-bg and data-color accept #RRGGBB. No inline styles. Buttons send a plain verb via data-action. Pass row IDs and choices as separate data-id and data-val attributes. The clicked button's data-id and data-val arrive as f.id and f.val (strings); reserve these names. Example: <button data-action='move' data-id='42' data-val='done'>…</button> matches if(action==='move'){const item=s.items.find(x=>String(x.id)===f.id); if(item)item.stage=f.val;} Never pack arguments into action. Mutate s FIRST, only then derive selected objects, results and HTML from the updated s. Each f.key comes from a named field or an explicit button data-key (lowercase ASCII, string, overrides the field). For row shortcuts use a DISTINCT verb from manual entry, e.g. confirmRow vs submitForm. Put data-scope on the button itself to send only its own parameters. Send every required value explicitly or resolve the full record by f.id from current state. Never read unrelated form defaults for row actions. Put data-scope on a div or article to isolate its fields and actions. Keep field names unique across the app. Trace each primary button into its branch with actual arguments. Ensure one click changes the right record exactly once or returns specific validation feedback. Disable unavailable actions. Use buttons for mutually exclusive options. No placeholder buttons or noop actions. Fields reset on click unless repopulated from s.
"""


INSTRUCTIONS = """Make a working personal mini-app. Output JSON in order {opening: string[], subjects?: array, source: string}. Send opening FIRST: 1–6 short pieces of real initial content (first exercise question, supplied item names, or actual starting quantities with units). These stream immediately and initialize s.opening. Use them in the first view and keep working on subsequent renders. No status, instructions, app title, solutions or invented records. Use [] if no useful starting data.
When visual subjects help choose what to work on, optionally include subjects (1–6 objects with label, Wikipedia article title for photo and/or accurate numeric lat and lon for map). Native A2UI renders these above/beside your program. f.selectedId is the zero-based subject index as a string on EVERY render. Read it directly, including when action is empty. Render the corresponding details, store separate edits per subject. Do not duplicate selectors. Omit subjects for abstract tasks.
Keep the full experience and content. Use compact JavaScript: store repeated data in tuples, render lists with map and one reusable template, share handlers by id, derive totals once. Reuse s.opening rather than duplicating its text. Skip code comments, indentation and redundant markup. Preserve all supplied items, requested counts and interactions. If the user leaves volume open, seed one useful working session with varied, reliable data. Reuse it across sessions with history, ordering and review where relevant. Avoid exhaustive lists of invented examples.
source is the BODY of a synchronous JavaScript function (s, action, f, esc). No outer function, markdown, DOM, network, imports, timers, handlers or CSS. Return an HTML string every call. Use JS template literals with SINGLE quotes for HTML attributes to avoid broken JSON escaping. Finish with an explicit return. Aim for concise source under 5000 characters. Use small local helpers for repeated controls. Avoid nested templates and long string concatenation. Example body pattern:
s.n ??= 0;
if(action==='increment') s.n++;
return `<section><strong>${esc(s.n)}</strong><button data-action='increment'>+1</button></section>`;
Use this syntax only, design the actual workflow from the request.
s is your persistent mutable JSON object. Initialize defaults for missing keys on every render. Keep only JSON data in s. Define helpers as local function declarations, never s.method. Initialize before derived reads, including on first open. Use an explicit apply button when input changes need recalculation. action is '' on open, then the clicked button's data-action string. f maps current input names in the nearest data-scope (default whole app) and trigger parameters to string values (checkbox '1' or ''). Read fields on actions including select changes. Handle actions before rendering. Use esc(value) on dynamic text and attributes.
Use raw numbers for math and round only for display. Format currency with up to two fractional digits and attach units once, only to matching quantities. No Intl. Distinguish extra capacity from maximum total.
Never invent a calendar anchor. Resolve relative dates from new Date() once when creating records: store actual local calendar dates alongside times. For yesterday subtract one calendar day with setDate. Never store a day only in a note or default old entries to today. Compute chronological order and intervals from full timestamps.
First render is a data contract. Read the original user_query again. Copy each supplied record into the initial state with its exact name, status, quantities and date. Expand repetitions into editable entries when tracked individually. Open the relevant period or selection. Verify every supplied record is reachable on first use. Never replace real entries with examples, including when names sound like field labels. Seed personal records only when supplied or explicitly requested. Generate actual content for practice and planning.
Design for the second visit. Keep reusable material separate from each run. Preserve completed work and resume the next useful action. Never invent personal history or mark an untried item as a failure.
Examples of effects, not layouts to copy:
- Moving an episode to editing keeps its notes and exposes the next production step right there.
- A booking conflict keeps the entered details and offers the nearest valid slot. Recheck availability before committing.
- Starting a new evaluation reuses the cases and freezes the previous results. Flag a regression only after a previous pass and a current failure. Show pending until comparison is possible.
Pick the effect that matters in this request. Test it mentally with two successive actions, a rejected action and reopening. Keep these checks private.
""" + INTERACTIONS + """Design the repeated task like a specialist app. Imagine the user coming back tomorrow. Open on the thing they work on, ready to act. Preserve supplied data. Use the user's language. Omit the app title, tutorials, KPI headers and redundant captions. One clear next action. Use short verbs.
Choose layout by the interaction. Use div class='focus' for a single task (h2 is the prompt, thin progress, inputs, feedback, next). Withhold solutions until an attempt. For choosing, show the actual alternatives on buttons. Keep stable IDs and use the exact same option value for rendering, handling and validation. For scored choices use [neutralPrompt,options,correctText,reason]. Keep solutions hidden until an attempt. Store selected text, not an index: if(action==='pick') s.choice=options[Number(f.val)]; const ok=s.choice===correctText; Render those same options with data-val equal to their index. Each correctText must occur exactly once among options. Vary positions. Reset choice on advance. Use class='split' for a main pane with a smaller contextual editor. For stage workflows use <div class='board'> with one <div data-group='Stage name'> per stage. Inside each group render ONLY direct <article> children, one per matching record with its own inline action. The renderer adds the heading, live count and empty treatment. Do not repeat them. Use this pattern also for other grouped card collections where counts matter.
Separate stage labels from movable records. "Alpha in review, Beta in drafts" seeds two records with those titles and stages. Never store titles as metadata on stages. Use ONE array with stable IDs, filter by stage after each action and derive all summaries from it. Verify the named items can each be moved on first open. Keep the creation form compact. Give a useful forward action a short destination label and a quiet way back. For comparisons highlight changes by the affected items. Reserve tables for actual cross-row comparison. Hide history, setup and secondary statistics inside <details><summary>...</summary>...</details>. Keep creation and editing close to the item. Never require retyping a known value.
Classes: grid (responsive equal columns), stack (tight vertical), toolbar (spread), row (inline, wraps), segments (related choices with one active), badge, muted, success, error. Buttons are quiet by default. Give one action class='primary' per task. Use secondary or quiet for lesser actions and active for selected. Pair data-icon with a short label or aria-label. Keep actions reachable on narrow screens. Confirm destructive bulk actions. Derive results from s, check invalid input, show concise feedback, preserve drafts on errors. Simulate the core flow and next visit. Keep code concise."""
