"""Small guest programs run only inside the browser's isolated QuickJS VM."""
import asyncio
import shutil
import subprocess

from pydantic import Field

from ai_engine.collection_plan import Record


class Program(Record):
    source: str = Field(min_length=10, max_length=16000)

    def compile(self, catalog_id):
        node = dict(id="root", component="CodeBlock", source=self.source, state={"@path": "/user/app"})
        surface = dict(surfaceId="app", catalogId=catalog_id, components=[node],
                       dataModel={"user": {"app": "{}"}})
        return dict(messages=[dict(version="1.0", createSurface=surface)], summary="", citations=[])


async def check_syntax(source: str) -> None:
    # Parse stdin only. Never run guest code in Node or expose the server environment.
    wrapped = '"use strict"; const run = function(s, action, f, esc) {\n' + source + '\n};'
    try:
        await asyncio.to_thread(
            subprocess.run, [shutil.which("node") or "node", "--check", "--input-type=commonjs", "-"],
            input=wrapped.encode(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            check=True, timeout=2, env={},
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("Program syntax check failed") from exc


INSTRUCTIONS = """Make a working personal mini-app. Output JSON {source: string} only.
source is the BODY of a synchronous JavaScript function (s, action, f, esc). No outer function, markdown, DOM, network, imports, timers, handlers or CSS. Return an HTML string every call. Use JS template literals with SINGLE quotes for HTML attributes to avoid broken JSON escaping. Finish with an explicit return.
s is your persistent mutable JSON object. Initialize defaults on empty {} on every render. Keep all data in s. action is '' on open, then the clicked button's data-action string. f is a map of all current input names to string values (checkbox '1' or ''). Read f only for clicks. Handle actions before rendering. Use esc(value) on dynamic text and attributes.
Example body: s.items ??= []; if(action==='add' && f.title.trim()) s.items.push(f.title.trim()); return '<section><input name="title" placeholder="Название"><button data-action="add">Добавить</button>'+s.items.map(x=>'<p>'+esc(x)+'</p>').join('')+'</section>';
Only these tags render: section (white rounded panel), div, article (card), header, h2,h3,p,small,strong,b,span,label,button,input,textarea,select,option,ul,ol,li,br,progress,table,thead,tbody,tr,th,td.
Only attributes: class (ONE of grid for adaptive columns, row for flex, secondary for quiet buttons, muted, active, error), data-action on button, disabled, placeholder, name (unique ASCII identifiers), value (including select), checked, min,max,step,type (text number date time checkbox range). No onchange. Each button MUST have a unique data-action. Include dynamic IDs and values directly in action, e.g. data-action="set:42:ok" then const [cmd,id,value]=action.split(':'). Do not rely on implicit fields or extra button attributes. Every f.key must have a corresponding named input. Ensure distinct outcomes use distinct actions. Avoid duplicate field names. Use buttons for mutually exclusive options. Fields reset on click unless repopulated from s.
Design for the user's repeated activity. Use their language, short precise copy, no generic intro or dashboard. Make the main action obvious. Use space, hierarchy and grouped controls. Preserve supplied data. Implement every control, derive results from current state, check invalid inputs and show feedback. Walk through the next session before delivering. Keep code concise."""
