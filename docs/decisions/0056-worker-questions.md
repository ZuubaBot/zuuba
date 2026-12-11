# 0056: The project manager routes questions between workers

A managed worker can ask another assigned worker in the same project for a fact or
an explanation. The manager matches the target, keeps routing state on the ledger,
and returns the answer to the requesting session. Both workers can be on any
checked-in machine that serves the project.

The engineering manager hat owns the exchange. It uses the existing pending and
resume commands, including sealed remote orders, and records identifiers and
delivery status on the ledger. This needs no new transport, AI tool integration,
or profile setting.

The first scope is an exchange between existing worker sessions. The project lease
still names one manager, and worker replies carry no authority to approve an action.

## Optional SSH transport

When configured locally for a peer, Zuuba sends sealed worker resumes, pending
reads and acknowledgments over a restricted SSH session. The SSH channel uses
standard input and output, so it needs no additional service or forwarding
port. Both paths verify the current lease and destination install, share the
watch lock and persist the same order ID before execution. Connection failures
and timeouts fall back to sealed Git orders. Authentication or host-key failures
are reported. Routine Git snapshots only advertise that an exchange is waiting.
The manager fetches its contents through SSH or the sealed Git fallback. The
Git code host still provides the lease and check-ins.

To enable SSH, update Zuuba on both machines. Configure a dedicated SSH identity
and pinned host key for the destination alias on the sender. On the receiver,
authorize the dedicated key with `restrict,command="<absolute-zuuba-path> --checkout
<absolute-project-checkout> receive-order"` on one line in its authorized keys.
This fixed command ignores caller arguments and handles only authenticated
Zuuba orders for that checkout. Keep the alias in the sender's local project
state in `order-ssh.json`, as a JSON object mapping the machine name to the SSH
host alias. Each machine that can hold the lease needs its own alias mapping
for the peers it can reach. Without a mapping, Zuuba uses sealed Git as usual.
