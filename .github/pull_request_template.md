<!--- Please provide a general summary of your changes in the title above -->

<!-- Stacked PR? Uncomment the next line and open the PR with `gh pr create --base <parent-branch>`. -->
<!-- Stacked on #N — merge that first. -->

## Pull request type

<!-- Please try to limit your pull request to one type, submit multiple pull requests if needed -->

Please check the type of change your PR introduces:

- [ ] Bugfix
- [ ] Feature
- [ ] Code style update (formatting, renaming)
- [ ] Refactoring (no functional changes, no api changes)
- [ ] Build related changes
- [ ] Documentation content changes
- [ ] Other (please describe):

## Assessment requirement

<!-- Which line of the assessment brief this PR delivers, quoted. Write N/A for tooling or chores. -->

>

## What is the current behavior?

<!-- Please describe the current behavior that you are modifying, or link to a relevant issue -->

Issue Number: N/A

## What is the new behavior?

<!-- Please describe the behavior or changes that are being added by this PR -->

-
-
-

## Testing

<!-- How did you verify this? Note any manual steps beyond the suite. Delete the lines that do not apply. -->

Backend (`cd backend`):

- [ ] `make unittests` passes
- [ ] `make lint` passes (black, flake8, mypy, isort)
- [ ] New/changed behaviour is covered by tests

Frontend (`cd frontend`):

- [ ] `npm run lint` passes
- [ ] `npm run build` passes (typecheck + production build)

Docker / config:

- [ ] `docker compose up --build` starts both services and the frontend reaches the backend

## Documentation

- [ ] README updated for any decision the brief leaves open (or none were made)

## Other information

<!-- Any other information that is important to this PR such as screenshots of how the component looks before and after the change -->
