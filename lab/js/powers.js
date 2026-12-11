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
