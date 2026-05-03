# TODO 

> This document contains thoughts about problems and next steps. You may add your own TODOs here if I approve them. Once a TODO is completed, you should prompt me to remove it from this file. 

## High Priority 

### New @evaluation/results/experiment_n subfolders 

I have already manually organized the experimental outputs into subfolders named by schema prefixes. Implement code that will create these automatically, and update any dependent code. 

### `summary.md` - Confusing [ID]


## Medium Priority 

### Merging with Main 

At some point, we will need to merge this branch with main. Consider what we can pull and merge from main without destabilizing our current structure too much. We need to catch up with main before we can commit over it. 

###  Terminal Output 

If possible, alter the order of the print statements from `run_checks.py` to output sequentially from 1-32. Only do this if it doesn't require overhauling the control flow of the program. 

## Low Priority  

We should move in the direction of better integrating the whole codebase into a single package: `datagenteer`. Familiarize yourself with what my collaborators have been doing in other folders. Come up with strategies for integrating what we have into a package. Harmonize dependencies. Design unit tests to ensure collaborators' work isn't broken by refactoring. 

