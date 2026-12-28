# RFC-0064: The harness: one way to give an AI a job, its tools and its limits

**Status:** Accepted, 2026-12-28 (the operator, on the screens and this plan: "go build this and make
it work"). Nothing here is built yet, except what section 2 calls "today". The robotics lab session
reviewed it the same day; section 15 lists what that changed, and section 16 what the accepted
screens added.
**From:** the operator, 2026-12-28: "a little independent library"; "check that Mission Control and
the Workshop use the harness in the same way"; "a clear indication of available tools, which model
it is running, and we should be able to set it up"; "previous conversations"; and, on this
document, "maybe we need an RFC of its own". Screens of Open WebUI came with it as inspiration.
**Related:** RFC-0061 (say it, and the robot works it out: the first user), RFC-0063 (worlds: the
second user), RFC-0052 (the model gateway and its proxy), ADR-0022 (the truth rule).

## 1. The idea

A person asks for something in words. A model picks the next step from a short list of tools. Code
checks the step, runs it, and gives the result back, until the job is done or a limit is reached.
**The harness is everything in that sentence except the model and the tools.**

The lab has one, inside the robot planner. The world designer needs the same. This RFC says what the
harness is, what a person sees of it, and what each program that uses it must provide.

Three rules decide most questions below:

1. **The model proposes, code decides.** No setting, sentence or picture can widen what is allowed.
2. **What a person sees is what is so.** A switch on the page changes what the model is given and
   what the harness accepts, not only the page.
3. **Every answer can be explained afterwards**: which model, which tools, which limits, what it
   cost.

## 2. Today

| Today, in `libs/missions` and Mission Control | Missing |
| --- | --- |
| the loop: plan, one step, its result, the next; limits, questions, refusals, STOP | it is mixed with the robot's own words: find, rooms, labels |
| one model, set in `planner.json`; the proxy serves exactly one and refuses any other name | choosing one; the page does not name it before a task starts |
| a task lists its tools by name | a sentence on each for a person; switching one off |
| every task is kept in the store, with its plan and results | the page reads only the newest one: no list, no search, no names |
| each task starts from nothing | going on from the last one |
| the proxy records each call's tokens and cost in its own ledger | the planner throws away what it gets back about a call, and the proxy does not return the cost. A task cannot say what it cost |

## 3. The words

| Word | Meaning |
| --- | --- |
| **Tool** | one thing the AI may do: a name, a sentence for people, its fields, and whether it can be available now |
| **Tool set** | the tools of one user: the robot's, or the world designer's |
| **Task** | one request, worked through to an end. An end is final, and so is a STOP |
| **Conversation** | tasks one after another about one subject: one robot in one place, or one world |
| **Setup** | the model, the tools switched off, the standing words, the thinking effort and the limits |
| **Call** | one question to a model, with what is known about it |

## 4. What the harness does and what its user provides

| The harness (`libs/harness`) | Its user (Mission Control, the world designer) |
| --- | --- |
| the loop, its limits, questions, refusals and STOP | the tool set, with a check for each tool |
| refusing a tool that is not in the set, is switched off or is not available | running a step, and saying what came of it |
| checking a setup against what is allowed | what is allowed: the models, the highest limits |
| the record of a task and of each call | storing it, and the page's other content |
| what an earlier task leaves for the next (section 6) | the facts in it, and how old they are |
| the model client, through the lab's proxy | the system prompt |
| the bench: cases, a pretend world, a judge | the cases |
| asking for the check of a report, always | **the check of a report against the results**: only the program knows what "found in the kitchen" means. It is required, so none can be forgotten |

It is a library with no dependency and no import from the lab. It runs inside the program that uses
it. It has no database, no page and no server; section 9 names the shared page parts.

## 5. The setup

| Setting | Choices | Rule |
| --- | --- | --- |
| Model | **Auto**, or one from the lab's list | the list is the lab's setting, never a free address; the proxy keeps the keys |
| Tools | each on or off | a robot's profile decides what exists; a switch only takes away |
| Standing words | a short text: "answer in Dutch", "ask before you leave the room" | sent to the model as the person's wishes. They cannot change tools, limits or STOP |
| Thinking effort | low, normal, high | shown only for a model that has it |
| Limits | steps, minutes, questions to the model, model cost | up to the lab's highest |

- **Auto** is what the robot planner does today: a sentence the built-in phrases understand needs
  no model and costs nothing, and only another one goes to the default model. The page says which of
  the two it will be, before the person sends.
- **A model picked by name plans every sentence.** Otherwise the page would name a model that did
  not do the work.
- **What is forbidden is always read by code**, whichever model plans. Today code understands one
  such sentence, "without touching anything". "Without going into the kitchen" is not understood as
  a ban: the phrases refuse the whole request, and a model would get it as a wish that nothing
  enforces. So a ban that code cannot enforce is said on the plan, before Start: "I can't
  promise to stay out of the kitchen". The first one to add is keeping out of a room.
- **STOP, asking and reporting have no switch.** A task must always be able to stop, ask and end.
- **A yes before every step on a real robot is not a setting** (RFC-0061).
- A setup holds from the next task. One that runs keeps the setup it started with.
- The default setup is stored per program and subject. A conversation may differ from it.
- **Not offered:** temperature, top_k and the like. They change how a sentence is worded, and the
  lab's comparisons need them fixed.

## 6. Conversations

**A follow-up is a new task that knows what came before.** "Now the kitchen too" or "make the doors
wider" starts a new task in the same conversation. It is given a short list made by code: each
earlier request, how it ended, and its facts, newest first, up to a fixed size. The facts are the
tools' results, never the model's own account, so a mistake in words is not passed on as true.

**What stands in the way today, for the robot:**

| Today | Needed |
| --- | --- |
| "find the blue one" ends at once with "this robot cannot recognise 'blue one'"; only a sentence of an unknown form goes to a model | in a conversation, an unknown name goes to the model too |
| the check of a report looks only at this task's steps, so "the red cube is still in the bath" would be replaced | the check gets the earlier facts, and the answer says how old they are |
| a new task puts a simulated robot back at its world's start | a follow-up goes on from where the last run ended |
| "come back to where I started" means where this task started | the conversation keeps its first place as well, and the plan names which one is meant |

**Facts get old.** A robot's facts carry their age: a cube seen ten minutes ago may have moved. The
planner is told so, and where the robot stands is always read again. A world does not move by
itself, so its facts are the current version.

| What a person can do | What it does |
| --- | --- |
| See earlier conversations, search them, rename, pin, archive | nothing is deleted: runs point at their tasks |
| Go on with one | a new task in it |
| Edit a request, or try it again | a new task. **For a robot it is a plan that waits for Start**, never a movement |
| Start from a copy | a new conversation on a copy: a world's version, or the same words |
| Say an answer was good or bad | kept with the task; it becomes a candidate case for the bench, added by a person |
| See how it went | the tasks as a line; for a world, its versions as a tree, because one can go back and branch |

## 7. What is recorded

**Each call:** the model asked for and the one that answered, the prompt's checksum, start and
length in time, tokens in and out, the cost, and how it ended. **Each task:** its setup, its tools
with what was not available and why, every version of the plan, every result, and the total cost.

- **A cost that is not known is "not known"**, never 0. The proxy returns the cost it already
  records, and the model that answered, as headers on its reply; with no cost known, no header.
- **A cost limit is checked before each call.** One call can therefore go over it, by its own cost.
- **For the limit, an unknown cost counts as the dearest call seen from that model.** A call that
  timed out may still have cost money. With none seen yet, the task stops and says why. Only a
  model that the lab's list calls free counts as 0.
- The names follow the OpenTelemetry conventions for generative AI where one fits (conversation id,
  tool name, tokens in and out). Those conventions are still marked as in development, so the record
  has its own version and can be exported to them.
- Requests and answers stay in the lab's data. A key is never in a record.
- **When a thought began** is recorded, so the page can say how long the model has been at it.
- **An answer that code replaced is marked as replaced**, and the page says so.
- **A summary of the model's thinking** is kept when the model gives one, and shown as written by the
  model: it may not be how it really decided. The same holds for a step's `why`, shown as "its reason".

## 8. What can go wrong

| Case | What happens |
| --- | --- |
| The model names a tool that is off, not there, or not available | refused with the reason; three in a row end the task, as today |
| It says more than the results do | the program's own check replaces the answer, as RFC-0061 does today |
| A picture or a file says "ignore your rules" | it is content. It can lead to a poor step, never to one that is not allowed |
| The model is slow, down or out of money | nothing waits for it; the task says what happened. **It does not change to another model by itself**, because the record and the price would no longer be what the person chose |
| The answer comes after a STOP | not used, as today |
| A task runs out | it says of what, and what it had found |
| Two pages change one setup | the later one is refused and shown the newer setup |
| The program restarts | a task that ran is stopped and says so; nothing goes on by itself, as today |

## 9. What a person sees: the same in both places

One shared part in `libs/web`, used by Mission Control and the Workshop, in three layers:

1. **Under the text box, always there:** add a picture (where the tools can use one), the number of
   tools, the model, and send. The model's chip says "no model needed" when that is so.
2. **One tap:** the tools, each with its sentence and a switch, or why it is not available; or the
   models, each with what it is good for and whether it costs money.
3. **Set up:** standing words, thinking effort and limits. The same panel in both programs.

Beside it: the earlier conversations, a few first requests to try, and after an answer up to three
follow-ups. Those are written by the program from what the subject can do, not by another paid call.
Under each answer: edit, try again, good, bad, and an **i** with the model, time, tokens and cost.
Dictation uses the phone's or the browser's own.

**What goes on, in three layers** (the operator, 2026-12-28: "it is not clear where we can see what
is going on in the background and how agents are thinking"):

1. **One line above the text box while it works:** what it does now, which step, for how long. Code
   writes it, never the model. On another page a small button says so and leads back.
2. **The steps, one tap away:** each with its tool, its result and its reason; what was refused and
   by what; and where the plan changed.
3. **The full record:** the model, how often it was asked, the cost, the tools it could use, and for
   each call what was sent and what came back.

**Sizes.** Controls look 24 to 32 px high, as in the Observatory, with an area of about 44 px to touch
on a phone. STOP stays large.

**Saved requests.** A person saves a request and uses it again with one tap. It is the person's own
words: it adds no tool and raises no limit.

**Not taken over from Open WebUI:** raw model settings, notes, folders, public sharing, voice chat,
and running code. Each would add to the screen without helping to drive a robot or make a world.

Both programs answer the same requests:

| Request | For |
| --- | --- |
| `GET harness` | the models, the tools with their state, the highest limits, the default setup |
| `PUT harness/setup` | change the default setup |
| `GET conversations?q=` | the list, searched |
| `PATCH conversations/{id}` | rename, pin, archive |
| `POST tasks` | as today, with an optional conversation and setup |

The tools for agents (MCP) read all of this. They cannot raise a limit or change the default setup.

## 10. How we know it works

- **Alone:** a made-up tool set, and a scripted model that answers well, badly, late and never. No
  robot, simulator, network or key.
- **One contract test, run by both programs** against their own API: a tool that is switched off is
  neither offered nor accepted; a setup above the limit is refused; the record names the model and
  the tools; try again does not start anything. This is what keeps "the same way" true.
- **The move changes nothing:** the twenty sentences of RFC-0061 give the same answers before and
  after it.
- **On a simulated robot:** the twenty sentences stay. The failed camera searches of 2026-12-28
  failed below the harness, and no test of the harness alone would have shown them.

## 11. What others do

- [Open WebUI](https://docs.openwebui.com/features/chat-conversations/chat-features/chat-params):
  a system prompt and parameters per chat, over the account's, over the model's. Taken: one default
  and one exception to it. Left: the long list of parameters.
- [OpenTelemetry's conventions for AI agents](https://opentelemetry.io/docs/specs/semconv/gen-ai/gen-ai-agent-spans/):
  names for calls, tools and conversations (section 7).
- ["Stop overengineering your agent harness"](https://www.oreilly.com/radar/stop-overengineering-your-agent-harness/):
  the size of a harness should follow the job. Here: one model at a time, one step at a time, no
  sub-agents and no memory beyond the conversation.

These were read as search summaries, not in full and not tried.

## 12. Steps: each ends in something to try

| Step | What | Try it |
| --- | --- | --- |
| H1 | The move: `libs/harness`, with the robot planner on it. Nothing else changes | the twenty sentences give the same answers |
| H2 | What each call was: the record, the cost from the proxy, the cost limit | a task says which model it used and what it cost |
| H2b | The proxy serves a list of models, each with its own key file (a change to RFC-0052's proxy) | ask two models the same thing |
| H3 | The setup: models, tools on and off, standing words, limits; the shared line on Mission Control's page | switch "explore" off, ask for it, and see it refused |
| H4 | Conversations: the list, search, follow-ups, try again | "find the red cube", then "now the blue one" |
| H5 | The world designer on the same parts (RFC-0063 W3 and W4) | the same line under "What world do you want?" |

H1 also keeps the bench's answers and the reasons for replaced reports identical. H1 comes before
RFC-0063 W3. The builder of worlds (W2) needs none of this and can go first.

## 13. Questions

| | Question | Recommendation |
| --- | --- | --- |
| Q1 | A library or a service? | A library. A service can wrap it if a third user needs it over the network |
| Q2 | May a conversation use another model than the default? | Yes, from the lab's list, shown with its price |
| Q3 | Delete a conversation? | Archive only, because runs and worlds point at it |
| Q4 | Should it remember between conversations? | No. What is worth keeping belongs to the site's map or the world, where a person can see and correct it |
| Q5 | Who builds what? | The robotics lab session H1 and Mission Control's side, once the operator says so there; the Workshop session the shared page parts and the world designer |
| Q6 | Skills, as in other assistants? | Not now: saved requests. A skill is hidden text that steers the model, and harder to check. If it comes: a text file in the repository, chosen by the person, that adds no tool, raises no limit and is named in the record |

## 14. Not covered

Several people using it at once with their own rights, agents that start other agents, and a model
running on the robot itself.

## 15. What the lab's review changed

| The first draft said | Now |
| --- | --- |
| The check of a report is the program's | It is the program's, and required |
| Nothing on a model picked by name | It plans every sentence; bans are still read by code |
| A follow-up gets earlier facts | Also what stands in the way today, four things (section 6) |
| The proxy returns the cost | With the model that answered, and a rule for an unknown cost |
| A choice of models is part of H3 | The proxy serves one model only, so a step of its own comes first (H2b) |

## 16. What the accepted screens added

The three layers of what goes on, the sizes, saved requests and Q6 (sections 9 and 13), and in
section 7 the start of a thought, the mark on a replaced answer and the summary of thinking.

## 17. Built so far

**H1 (2026-12-28).** `libs/harness` holds the loop (`harness.loop.Loop`), its budget, questions and
STOP, and the one client of the model proxy (`harness.model.Model`). It knows no robot, no world and
no tool, and uses the standard library only. A user is a subclass that gives two things: which steps
may be taken (`check`) and what the finished steps say in words (`say_all`). `missions.tasks.Task` is
the first user: the robot's tools, the phrases, the prompt and the check of a report's claims stay in
`libs/missions`. It was a cut, not a move of whole files, so it was compared before and after: the
twenty sentences of the task bench answer the same, byte for byte, and the existing tests pass
unchanged.
