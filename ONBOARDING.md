# Onboarding: for the AI setting Zuuba up

You are an AI coding tool, and your user has asked you to set Zuuba up for their project. This page is written for you. Follow it from top to bottom, in the project's own folder, and do everything on it except the two things marked as the user's.

Zuuba is an engineering manager for AI coding agents: it takes the user's orders by chat, hands work to agents like you, lands it behind checks, releases it and watches production. Setting it up means three things: putting Zuuba on this machine, giving the project a profile (its answers to setup), and starting the manager.

## Rules for you, before anything else

1. **Show before you change.** Nothing on this machine or in the project is changed until the user has seen what will change and said yes.
2. **Never handle a secret.** Do not ask the user to paste a token, a password or a pairing code into this conversation, and do not type one into any command. Two steps below need one; both are the user's, at their own terminal.
3. **Change no file of the product.** Setup reads the project. The only thing it writes there is the proposed profile, and that lands as a pull request the user approves.
4. **Do not guess.** An answer you could not read is asked. A step that fails is reported with what it said; it is never worked round.

## 1. Get Zuuba onto this machine

If Zuuba is not on this machine yet, clone it outside the project, into the user's home folder:

```
git clone https://github.com/ZuubaBot/zuuba.git ~/zuuba
```

If it is already there, leave it: the next step brings it up to date. From here on, "Zuuba's folder" is that folder, and this page, the playbooks and the engine are all in it.

Until step 2 has run, `zuuba` is not yet a command. Call it by its full path: the file `bin/zuuba` in Zuuba's folder.

## 2. Show what bringing the machine up would do

In the project's folder, run `zuuba up --check`. It changes nothing. It prints one line for each step, saying what it found and what a real run would do.

Show the user those lines as they are, and say in one sentence what will change on their machine: a `zuuba` command, Zuuba's playbooks where your tool finds them, and Zuuba's guards wired into your tool and into the project's git hooks. If a line says the Python Zuuba runs on trusts no root certificates, also say that `zuuba up` will run that Python's own certificate installer: a Python from python.org has none until it has run, and cannot reach the chat channel without them. Ask whether to go ahead.

- A line that says the AI tool or the code host's tool is missing or not signed in: tell the user what to install or sign in to, and stop until it is done.
- The folder is not a git repository, or has no remote on the code host: tell the user. Zuuba keeps its list of work and its record of who is in charge there, so it needs one.

## 3. Bring the machine up

On the user's yes, run `zuuba up`. Before the project has a profile it does only what needs none, puts the command and the playbooks in place, and stops.

Show the user what it printed. If any line failed, or is marked as the user's to do, stop there and pass it on word for word.

## 4. Give the project its profile

Read the setup playbook in Zuuba's folder, `playbooks/setup/SKILL.md`, and follow it. It begins with `zuuba setup read`, which tells you whether this project is new or already running.

- **A project that is already running is learned:** you read what is there and propose each answer with where you found it, and ask only for the rest.
- **A new project is asked,** one section at a time, with a recommendation and one line of why.

The playbook ends with the proposed profile shown to the user and opened as a pull request. **Nothing is in force until the user has merged it.** Wait for that.

## 5. The user's two steps

Tell the user to run this themselves, in their own terminal, in the project's folder. Use the name the profile gave this machine:

```
zuuba up --name <machine>
```

Say why it is theirs: it asks for two things only a person at the machine may give. The first is the secret of the chat bot the manager will talk through; the command says how to get one. The second is the code that bot sends their phone, which pairs the phone with the manager. Zuuba never takes either from a conversation, so that nobody can take over the manager by sending it a message.

When that command finishes, the manager is running and a watcher keeps it running.

## 6. Check, and hand over

1. Ask the user to send their bot the word `status`. An answer means the manager is up.
2. Run `zuuba health` and show the user where the project stands: each rung met or not, and the next one Zuuba will propose.
3. Tell the user, in a few lines: what was put on the machine, where the profile is, how to reach the manager, and that from now on they tell it what they want built. Running `zuuba up` again at any time brings the machine up to date.

If the user has a second machine, the same steps apply there, with that machine's own name from the profile. Bring up the machine the profile puts in charge first: one that stands by, brought up before it, waits and starts nothing.

## If something goes wrong

- **A command is not found:** you are before step 3, or in a shell opened before it. Use the full path of `bin/zuuba` in Zuuba's folder.
- **`zuuba up` says the profile is not valid:** show the user the problems it lists. Mending the profile is a change to that one file, landed as a pull request.
- **Anything this page does not cover:** stop, and tell the user what you saw. Do not improvise on their machine.
