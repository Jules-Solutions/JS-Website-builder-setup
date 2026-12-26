---
version: alpha
name: "Harbour Bakery"
description: "Invented for the tests. A white counter, dark blue type and one orange."
source: "clean.html"
observed: "invented"
colors:
  primary: "#D9622B"
  primary-hover: "#F08A55"
  on-primary: "#FFFFFF"
  background: "#FFFFFF"
  surface: "#F3EEE6"
  text: "#1D2B3A"
  line: "#D8D2C6"
  outline: "#5C6B7A"
  error: "#B3261E"
typography:
  h1:
    fontFamily: "Harbour Serif"
    fontSize: "56px"
    fontWeight: 400
    lineHeight: 1.1
  h2:
    fontFamily: "Harbour Serif"
    fontSize: "clamp(1.5rem, 1rem + 1.6vw, 2.5rem)"
    fontWeight: 400
    lineHeight: 1.2
  body:
    fontFamily: "Verdana"
    fontSize: "17px"
    fontWeight: 400
    lineHeight: 1.6
  button:
    fontFamily: "Verdana"
    fontSize: "15px"
    fontWeight: 700
spacing:
  stack: "16px"
  gutter: "40px"
  section: "96px"
rounded:
  none: "0px"
motion:
  feedback:
    duration: "200ms"
    timingFunction: "cubic-bezier(0.2, 0.8, 0.2, 1)"
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.on-primary}"
    typography: "{typography.button}"
    rounded: "{rounded.none}"
    padding: "14px 22px"
  button-outline:
    backgroundColor: "{colors.background}"
    textColor: "{colors.text}"
    typography: "{typography.button}"
    rounded: "{rounded.none}"
    padding: "14px 22px"
  card:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.text}"
    rounded: "{rounded.none}"
    padding: "24px"
---

# Design language of the Harbour Bakery

## Overview

A white counter, dark blue type and one orange. [S] Everything is square and quiet. [M]

## Colors

| Role | Value | Where | Source |
|---|---|---|---|
| Orange | `#D9622B` | one button per view, the closing band | [M] |
| Surface | `#F3EEE6` | cards | [M] |

## Do's and Don'ts

- Do close every page with the orange band. [S]
- Never put an orange frame around a card; orange
  belongs to the one action. [A]
- Nothing moves by itself. [M]

## Questions for the owner

- Which colours stand for success?
