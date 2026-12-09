"use client";

// Reveal structure adapted from Magic UI Blur Fade, Dillion Verma, MIT.
import { motion, useReducedMotion } from "motion/react";
import { useState, type ReactNode } from "react";

export function Reveal({children}: {children:ReactNode}) {
  const reduced = useReducedMotion();
  const [visible, setVisible] = useState(false);
  return <motion.div initial={false} animate={visible && !reduced ? { y:[5,0] } : undefined}
    onViewportEnter={() => setVisible(true)} viewport={{once:true, amount:0.2}}
    transition={{duration:0.34, ease:"easeOut"}}>{children}</motion.div>;
}
