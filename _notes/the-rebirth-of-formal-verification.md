---
title: "The Rebirth of Formal Verification"
date: 2027-01-02
tags: [formal-verification, ai, software]
image: /images/formal-verification-2139303066310770688.jpg
image_width: 1456
image_height: 583
twitter_card: summary_large_image
excerpt: "Formal verification is suddenly cool. AI is changing the cost of proving software correct—and the case for using it."
---

![A timeline of articles discussing whether formal methods are cool]({{ site.baseurl }}/images/formal-verification-2139303066310770688.jpg)

*Also published on [X](https://x.com/sambharia/status/2139306842404909231).*

Formal Verification is suddenly cool. AI models today can easily write code, and exploit vulnerabilities in software: the focus has shifted from writing code to verifying that the code is secure and reliable. Formal verification could provide this guarantee that the software is bug free, and now that agents can do the most boring-difficult parts of formal verification, everybody is giving in the hype and claiming that they’re now using formal verification to make their code correct.

## What is Formal Verification?

Formal verification is a way to mathematically verify software. It uses mathematical models and logical reasoning to prove that specified properties of a program hold true across all possible behaviours within a defined model.

A unit test checks whether a program behaves correctly for a given input. Formal verification can prove that a property holds for every possible input under a given set of assumptions.

## The Rebirth of Formal Verification

Historically, Formal Verification was too expensive to produce, making it accessible only for mission critical software. It required around 20 PhD-level experts for every 10,000 lines of code, often times the proof would result in 20-50x times the code.

AI is reshaping this.

Two forces are acting together in the world right now:

1. AI is really good at finding and exploiting software vulnerabilities.

1. The cost of writing code has reduced dramatically with AI, the bottleneck is now code review and verification.


## The case for Formal Verification

Formal verification sits at the intersection of 3 vectors simultaneously:

1. **Urgency.** It’s the wild west for cybersecurity right now. AI is making it increasingly cheaper to discover and exploit vulnerabilities in software. Formal verification offers a way to mathematically rule out entire classes of bugs.

1. **High economic value.** A single vulnerability in a widely used software library can affect millions of applications. The economic value of verifying such a library extends to every application that depends on it.

1. **High AI leverage.** Formal verification is finally accessible to developers building applications. Previously, it requires Ph-D level experts, AI on the other hand is really good at automating big chunks of verification.

![Formal verification at the intersection of urgency, value, and AI leverage]({{ site.baseurl }}/images/formal-verification-2139303978546659328.jpg)

Formally verified software has already gained interest from AI labs — Anthropic in their post “[LLMs are making formal software verification feasible at a much larger scale](https://www.anthropic.com/research/formal-verification)” talks about how they are using Formal Methods to find vulnerabilities in OS software with [@theoremlabs](https://x.com/theoremlabs) , and Google released [AlphaProof that uses Formal Verification](https://deepmind.google/blog/introducing-alphaproof-code/).

[@bcherny](https://x.com/bcherny) and [@poteto](https://x.com/poteto) have shown interesti in Formal verification for their projects.

https://twitter.com/bcherny/status/2102543349102338309

https://twitter.com/poteto/status/2111926622278521253

## The case against Formal Verification

Formal verification isn’t a silver bullet. Even if AI makes it cheaper and easier to use, formally verified software can still have bugs. Here’s why:

1. **The specification could be wrong.** A specification is a precise description of what we want the program to do. A proof checks whether the program does what the specification says. But if we forget something or write the wrong requirement, the proof can be correct and the software can still have bugs.

1. **The assumptions might not hold.** A proof usually says: *if these conditions are true, then the program will behave as expected*. For example, we can prove that binary search finds an item if the input list is sorted. If the list isn’t sorted, the proof no longer guarantees it will work.

1. **The proof might not cover the whole system.** We might verify one part of an application, but it still depends on other code, the operating system and hardware. A bug in any of these—or in how they interact—can still cause the system to fail.

here’s a few articles I found interesting for the case against Formal verification

https://twitter.com/zeeg/status/2130084769702830190

Here’s some resources I found useful:

1. [Computer Things by Hillel Wayne](https://buttondown.com/hillelwayne) aka “The formal verification guy”

1. [Formal Verification Is not verifiable](https://alperenkeles.com/posts/formal-verification-is-not-verifiable/)

1. [The case against formal verification](https://ivan-gavran.github.io/0-social-processes-paper)

## Ending

Formal verification is promising. It’s another tool in toolkit working to make software more robust and secure. Lots of software in 2027 will be rewritten to fix vulnerabilities, and with AI, developers can finally use Formal verification to make applications secure mainstream software developers.

Coding is largely solved, I suspect the next step to achieve Code super intelligence is to automate verification, and complete the flywheel where we can generate bug free code on demand for any use case.

---

Thanks [@swyx](https://x.com/swyx) for “Learning in Public” post
