//! Skipping silence while recording: a gate that keeps speech and a little around it, and leaves long
//! pauses out of both the engine's input and the kept recording. An energy gate with a floor that follows
//! the room (the quietest moment of the last seconds): speech is anything clearly above it.
const BLOCK: usize = 320; // 20 ms at 16 kHz
const PRE_ROLL: usize = 15; // blocks kept before the first voiced block (300 ms)
const TAIL: usize = 25; // blocks kept after the last voiced one (500 ms)
const MARK_AFTER: usize = 150; // a pause of this many dropped blocks (3 s) gets a time mark when speech resumes

pub struct Gate {
    floor: f32,
    /// the rolling blocks before the decision (kept when speech starts)
    /// the last blocks and whether each was kept (an unkept one goes out when speech starts)
    history: std::collections::VecDeque<(Vec<f32>, bool)>,
    tail_left: usize,
    dropped_in_a_row: usize,
    started: bool,
    /// set when a time mark belongs at the position of the next kept block
    pub mark_due: bool,
    pub kept: usize,
    pub dropped: usize,
}

impl Default for Gate {
    fn default() -> Self {
        Gate { floor: 0.02, history: Default::default(), tail_left: 0, dropped_in_a_row: 0, started: false, mark_due: false, kept: 0, dropped: 0 }
    }
}

fn rms(block: &[f32]) -> f32 {
    (block.iter().map(|x| x * x).sum::<f32>() / block.len().max(1) as f32).sqrt()
}

impl Gate {
    /// A block to decide on: returns the samples to keep (possibly several blocks, with the pre-roll) and
    /// whether a time mark goes in front of them.
    pub fn push(&mut self, block: &[f32]) -> Option<Vec<f32>> {
        let level = rms(block);
        // the floor follows the quietest moment (rising slowly, falling at once)
        if level < self.floor {
            self.floor = level;
        } else {
            self.floor = (self.floor + 1e-5).min(0.05);
        }
        let voiced = level > (self.floor * 3.0).max(0.0045);
        let mut out = Vec::new();
        let mut keep = voiced || self.tail_left > 0;
        if voiced {
            if !self.started {
                self.started = true;
            } else if self.dropped_in_a_row >= MARK_AFTER {
                self.mark_due = true;
            }
            if self.dropped_in_a_row > 0 || !self.history.iter().all(|(_, k)| *k) {
                // the blocks that were not kept (silence just before the word) join the output, so the first word is whole
                for (b, kept_before) in self.history.drain(..) {
                    if !kept_before {
                        out.extend_from_slice(&b);
                        self.dropped = self.dropped.saturating_sub(1);
                    }
                }
            }
            self.dropped_in_a_row = 0;
            self.tail_left = TAIL;
        } else if self.tail_left > 0 {
            self.tail_left -= 1;
        } else {
            keep = false;
        }
        self.history.push_back((block.to_vec(), keep));
        if self.history.len() > PRE_ROLL {
            self.history.pop_front();
        }
        if !keep {
            self.dropped_in_a_row += 1;
            self.dropped += 1;
            return None;
        }
        self.kept += 1;
        out.extend_from_slice(block);
        Some(out)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn tone(block: &mut [f32], amp: f32, t: &mut usize) {
        for x in block.iter_mut() {
            *x = amp * (2.0 * std::f32::consts::PI * 220.0 * *t as f32 / 16000.0).sin();
            *t += 1;
        }
    }

    #[test]
    fn silence_before_speech_is_dropped_and_speech_is_kept_whole() {
        let mut g = Gate::default();
        let mut t = 0;
        let (mut block, mut kept_samples, mut marks) = ([0f32; BLOCK], 0usize, 0usize);
        for i in 0..600 {
            tone(&mut block, if (100..300).contains(&i) { 0.1 } else { 0.0 }, &mut t);
            if let Some(out) = g.push(&mut block) {
                if g.mark_due {
                    marks += 1;
                    g.mark_due = false;
                }
                kept_samples += out.len();
            }
        }
        // 200 voiced blocks + the 500 ms tail are kept; the 300 ms before the first word go out with it
        assert_eq!(g.kept, 225, "kept blocks");
        assert_eq!(kept_samples, 240 * BLOCK, "samples kept (with the pre-roll)");
        assert_eq!(marks, 0, "the first speech gets no mark");
        assert!(g.dropped > 340);
    }

    #[test]
    fn a_long_pause_is_left_out_and_marked_when_speech_returns() {
        let mut g = Gate::default();
        let mut t = 0;
        let mut block = [0f32; BLOCK];
        let mut marks = 0;
        for i in 0..1200 {
            let speech = (0..100).contains(&i) || (600..700).contains(&i);
            tone(&mut block, if speech { 0.1 } else { 0.0 }, &mut t);
            if g.push(&mut block).is_some() {
                if g.mark_due {
                    marks += 1;
                    g.mark_due = false;
                }
            }
        }
        assert!(g.kept < 300, "kept {} blocks", g.kept);
        assert_eq!(marks, 1, "one mark where the speech resumed after the pause");
    }
}
