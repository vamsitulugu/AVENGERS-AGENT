# Run from C:\Users\vamsi\avengers : adds the power list for every hero to the Agents tab
$utf8 = New-Object System.Text.UTF8Encoding $false
$lab = Join-Path (Get-Location) 'lab'
$panel = Join-Path $lab 'js\panel.js'
$text = [IO.File]::ReadAllText($panel)
if ($text.Contains('agentCard')) { Write-Host 'Already installed.'; exit }
$a1 = "// The command centre"
$a2 = "  const ICONS = {"
$a3 = "if (name === 'Agents') return log.replaceChildren(...IDS.map(hero));"
foreach ($a in @($a1, $a2, $a3)) { if (-not $text.Contains($a)) { Write-Host "Cannot find: $a  (panel.js is different from expected, nothing changed)"; exit 1 } }

$powers = @'
// What each hero can do, taken from the tools the core gives them. Shown in the Agents tab.
export const POWERS = {
  IRON_MAN: {
    role: 'Engineering: files, folders, code and the terminal',
    powers: [
      ['Files and folders', 'Find, read, create and open files; browse any folder in your home folder'],
      ['Folder tidy-up', 'Preview, apply and undo a clean-up of Downloads or Desktop. Never deletes'],
      ['Move and copy', 'Move or copy files and folders (asks you first, never overwrites)'],
      ['Terminal and PowerShell', 'Runs the exact command you give (asks first, dangerous ones are blocked)'],
      ['Git', 'Shows git status and git diff for your projects'],
      ['Documents and maths', 'Reads PDF, Word and text files; calculator and unit converter'],
    ],
    try: ['Organize my Downloads folder', 'Find my resume file', 'Show git status', 'Read the file notes.txt'],
  },
  CAPTAIN: {
    role: 'Planning, memory, study and daily life. Leads team mode',
    powers: [
      ['Tasks and notes', 'Add, list and complete tasks; save and read notes'],
      ['Long-term memory', 'Remember, recall and forget things, stored only on this laptop'],
      ['Reminders and briefing', 'Reminders at a clock time and one daily briefing of your whole day'],
      ['Study coach', 'Flashcards and quizzes, exams, study plans, grade calculator, summaries of PDF or Word files'],
      ['Life tracking', 'Spending, habits, journal, routines, shopping and packing lists'],
      ['Health logs', 'Water, sleep and medicine tracking. Records only, no medical advice'],
      ['Team mode', 'Splits a big job into steps and hands each step to the right hero'],
    ],
    try: ['Add a task: finish the report', 'Remember that my exam is on Friday', 'Brief me on today', 'Quiz me with my flashcards'],
  },
  SPIDER_MAN: {
    role: 'Awareness and communication: clipboard, alerts and system status',
    powers: [
      ['Clipboard', 'Read what you copied or put text on the clipboard'],
      ['Speak and notify', 'Say something aloud or send a desktop notification'],
      ['System status', 'CPU, RAM, disk, battery and GPU, plus the time and date'],
      ['Screenshots', 'Takes a new screenshot and saves it as a PNG'],
      ['Focus timer', 'Pomodoro and focus sessions, and reminders'],
      ['Quick tools', 'Calculator, unit converter, terminal command and git status'],
    ],
    try: ['How much battery is left?', 'Start a 25 minute focus timer', 'What is on my clipboard?', 'Take a screenshot'],
  },
  HULK: {
    role: 'Execution: opens apps, types, clicks and runs approved commands',
    powers: [
      ['Open and close apps', 'Notepad, Calculator, Paint, Explorer, Chrome, Edge and Terminal (closing asks first)'],
      ['Type into windows', 'Types text into any open window, and lists the open windows'],
      ['Open anything', 'Opens files, folders and web links with the default app'],
      ['Click controls', 'Looks inside a window, then clicks the button or control you name'],
      ['Files and screen', 'Screenshots, move and copy files (asks first)'],
      ['Commands', 'Runs PowerShell or terminal commands after you approve; system status and calculator too'],
    ],
    try: ['Open notepad and write ten lines about space', 'Open chrome', 'Close calculator', 'List my open windows'],
  },
  BLACK_WIDOW: {
    role: 'Research: finds answers on the web and always shows sources',
    powers: [
      ['Web research', 'Searches the web, reads the top pages and answers only from what she found, with links'],
      ['Search and read pages', 'Raw web search results, or the full text of any page'],
      ['Browser control', 'Opens a page in the automated browser, reads it, and clicks things (clicking asks first)'],
      ['Reports', 'Saves a research report to a file (asks first)'],
      ['Documents', 'Reads and summarises PDF, Word and text files'],
      ['Quick maths', 'Calculator for numbers found during research'],
    ],
    try: ['Research the latest news on electric cars', 'Search the web for Odisha weather', 'Summarise the file report.pdf', 'Research and save a report on AI agents'],
  },
};
'@
$card = @'
  // Agents tab: one card per hero with what that hero can do and things to try
  const agentCard = (id) => {
    const P = POWERS[META[id].label], c = el('div', { className: 'acard' });
    c.style.setProperty('--c', hex(id));
    if (!P) return hero(id);
    c.append(hero(id), el('p', { className: 'role', textContent: P.role }),
      el('ul', { className: 'powers' }, ...P.powers.map(([t, d]) => el('li', {}, el('b', { textContent: t }), el('span', { textContent: d })))),
      el('div', { className: 'try' }, el('em', { textContent: 'Try saying' }), ...P.try.map((q) => btn(q, () => { input.value = q; input.focus(); }, 'chip'))));
    return c;
  };
'@
$css = @'
/* ===== agent power cards ===== */
#panel #log .acard{white-space:normal;margin-bottom:14px;padding:6px 14px 14px;border:1px solid #1d3c6b;border-left:4px solid var(--c);border-radius:14px;background:linear-gradient(160deg,#0b1a33,#07111f)}
#panel #log .acard .hero{margin:0;padding:6px 0;border:0;background:none;box-shadow:none}
#panel .acard .role{margin:0 0 10px;color:#9fc2ee;font-size:13px}
#panel .acard .powers{list-style:none;margin:0 0 12px;padding:0;display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:8px}
#panel .acard .powers li{display:flex;flex-direction:column;gap:2px;padding:9px 12px;border:1px solid #1a3560;border-radius:10px;background:#0a1730;line-height:1.35}
#panel .acard .powers b{color:var(--c);font-size:13px}
#panel .acard .powers span{color:#b9c9e2;font-size:12.5px}
#panel .acard .try{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
#panel .acard .try em{font-style:normal;color:#7f95b8;font-size:12px;margin-right:4px}
#panel .acard .chip{padding:5px 12px;border-radius:999px;font-size:12px;background:#0d2145;border-color:#244a85;color:#d6e6ff}
#panel .acard .chip:hover{border-color:var(--c);box-shadow:0 0 10px color-mix(in srgb,var(--c) 50%,transparent)}
'@

[IO.File]::WriteAllText((Join-Path $lab 'js\powers.js'), ($powers + "`n"), $utf8)
$text = $text.Replace($a1, "import { POWERS } from './powers.js';`n" + $a1)
$text = $text.Replace($a2, $card + "`n" + $a2)
$text = $text.Replace($a3, "if (name === 'Agents') return log.replaceChildren(...IDS.map(agentCard));")
[IO.File]::WriteAllText($panel, $text, $utf8)
$cssFile = Join-Path $lab 'panel.css'
$old = [IO.File]::ReadAllText($cssFile)
if (-not $old.Contains('agent power cards')) { [IO.File]::WriteAllText($cssFile, $old + "`n" + $css + "`n", $utf8) }
Write-Host 'Done: lab\js\powers.js added, panel.js and panel.css updated.'
