# Phase 9 - the Brain thinks (free failover chain + no more "rule failed = final")

1. A strict rule that fails no longer ends the request: the Brain takes the whole request and tries another way.
2. Hosted brain with failover. The Brain asks the providers in the order of brain_api.json. When one hits its limit (or its key/model fails),
   it is paused (for as long as the provider says, up to 6 hours) and the next one answers. The local model is always last and never runs out.
   The console prints which one is thinking.

## Setup
1. Free keys (no card): console.groq.com/keys, aistudio.google.com/apikey, cloud.cerebras.ai, openrouter.ai/keys
2. Copy brain_api.example.json to brain_api.json. Paste your keys. DELETE the lines of providers you did not get a key for
   (lines still saying PASTE_... are ignored anyway). Order = best first.
   Same provider twice with a different "model" is fine: limits are per model, so a small model is a good extra step.
3. Restart the Avengers. brain_api.json is git-ignored: keys are never pushed.
Env alternative: AVENGERS_BRAIN_API_KEY (+ _PROVIDER, _API_MODEL, _API_BASE) is tried first.

## Privacy
Requests and what the Brain reads (file text, screen text, web pages) go to whichever provider answers. Delete brain_api.json to go fully local.
Free models and limits change: if a provider starts failing, set its "model" in brain_api.json.
