# 10x money allocation

### The Main Problem
When saving money, it’s often necessary to allocate it toward specific goals. For example, some money is set aside for treats and everyday needs, some for a goal we want to achieve in a few years, and some for retirement. Keeping all your savings in separate bank accounts is impractical—maintaining multiple accounts often requires meeting specific conditions for each one to keep the account fee-free or to keep a promotion active. It would be much more convenient to keep the money in a single savings account. The challenge is knowing exactly how much money has been set aside for a specific goal, especially considering the monthly compounding of interest.

### Minimal Feature Set
- A simple website where you can create an account to track your funds. Hosted on mikr.us frog (https://frog.mikr.us/).
- To create an account, a new user simply needs to provide a unique username and password
- Users log in with their username and password
- The administrator (a permanent account) can delete other users but cannot perform any other actions on other accounts.
- The expected number of users is a maximum of a dozen or so, or several dozen
- Users should be able to add a maximum of a few goals they want to save for. After creating an account, they must add at least one goal; additional goals can be added later. When adding a goal, users can specify how much money is allocated to it.
- An extremely simple interface on the website displaying the balance for each defined goal. The menu includes the option to add or remove a goal.
- Deleting a goal clears all funds assigned to it, provided those funds are not already zero.
- Users manually add deposits and withdrawals, specifying which goal the transaction applies to.
- A special type of deposit is interest capitalization. Users enter the amount of money they received from interest capitalization themselves. These funds are distributed among all goals in proportion to each goal’s balance at the time the interest receipt entry is added.
- A similar mechanism applies to any account maintenance fees—the balance of all goals is reduced proportionally to their respective balances.
- It is not possible to set a negative balance for any of the goals.

### What Is Not Included in the MVP
- Email verification, etc.
- Modifying completed deposits/withdrawals.
- Generating summary charts, reports, etc.