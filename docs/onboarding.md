# Existing-project onboarding

Use `init` for a new project without conflicting template files. Use onboarding
when an existing project already has instructions, skills or registries:

```sh
python3 /path/to/AgentHarbor/agentharbor.py --project /path/to/project onboard preview
python3 /path/to/AgentHarbor/agentharbor.py --project /path/to/project onboard apply --review TOKEN
python3 /path/to/AgentHarbor/agentharbor.py --project /path/to/project docs check
```

Replace TOKEN with the `review` value from the preview. Preview writes nothing;
it lists every template as `create` or `preserve`. The token binds the project
path, template contents and existing destination contents. Changed destinations
or templates require a fresh preview. Existing `.agentharbor` state is refused:
this command is first-time onboarding, not an upgrade or reset.

Apply creates the private database/config and missing template files. Existing
files remain byte-for-byte unchanged and retain authority. Conflicting templates
are saved under `.agentharbor/template-candidates/`, outside Git publication.
Compare those candidates manually and merge only the relevant instructions under
the project's existing authority. AgentHarbor does not silently append its
policies or claim agents have adopted them. `manual_review_required` identifies
these conflicts. Review candidates are not automatically executed or loaded.

Run `docs check` to see missing links, character budgets and skill-format issues;
this is structural validation, not proof that preserved instructions match the
AgentHarbor workflow. Original project rules take precedence. Budget overrides
remain in the private configuration.

A per-project directory lock serializes cooperating initializers. Symlink paths,
non-file collisions and existing files over 2 MiB are refused before state
creation. This is cooperative coordination, not protection against another
process editing project files outside AgentHarbor. Interrupted or failed apply
may leave partial state/templates: preserve them and inspect the error; do not
remove state or rerun `init` to force recovery. Automatic rollback, upgrades and
uninstall are not implemented yet.

For Git projects, initialization adds `/.agentharbor/` to the local Git exclude
file without changing tracked `.gitignore`. Check your publication rules before
copying project snapshots or candidates elsewhere. No host services, account
profiles or system configuration are installed by onboarding.
