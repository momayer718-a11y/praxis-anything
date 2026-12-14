//! Bounded literal byte matching used by session stdout readiness.
//!
//! This matcher does not itself implement waiting,
//! readiness timeouts, cancellation, output consumption, or UTF-8 decoding. UTF-8
//! literals can be supplied as bytes; NUL and invalid UTF-8 are equally valid.
//! KMP scans each supplied chunk in linear amortized time, retains no stream
//! output and uses O(pattern length) memory. Returned positions count raw bytes,
//! starting at zero, across all chunks. The first match is sticky.
use std::fmt;

pub const MAX_PATTERN_BYTES: usize = 4096;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Error {
    EmptyPattern,
    PatternTooLong,
    ByteCountOverflow,
}
impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(match self {
            Self::EmptyPattern => "readiness pattern must not be empty",
            Self::PatternTooLong => "readiness pattern exceeds 4096 bytes",
            Self::ByteCountOverflow => "readiness input byte counter overflow",
        })
    }
}
impl std::error::Error for Error {}

#[derive(Debug, Clone)]
pub struct Matcher {
    pattern: Vec<u8>,
    prefix: Vec<usize>,
    partial: usize,
    total: u64,
    first: Option<u64>,
}
impl Matcher {
    pub fn new(pattern: &[u8]) -> Result<Self, Error> {
        if pattern.is_empty() {
            return Err(Error::EmptyPattern);
        }
        if pattern.len() > MAX_PATTERN_BYTES {
            return Err(Error::PatternTooLong);
        }
        let mut prefix = vec![0; pattern.len()];
        let mut matched = 0;
        for i in 1..pattern.len() {
            while matched > 0 && pattern[i] != pattern[matched] {
                matched = prefix[matched - 1];
            }
            if pattern[i] == pattern[matched] {
                matched += 1;
            }
            prefix[i] = matched;
        }
        Ok(Self {
            pattern: pattern.to_vec(),
            prefix,
            partial: 0,
            total: 0,
            first: None,
        })
    }

    /// Returns the first matched start offset, including on subsequent calls.
    /// Counts the entire accepted chunk even when a match occurs partway through.
    /// Overflow rejects the entire chunk without changing ANY matcher state;
    /// this applies even after matching. Empty chunks are harmless observations.
    pub fn feed(&mut self, bytes: &[u8]) -> Result<Option<u64>, Error> {
        let count = u64::try_from(bytes.len()).map_err(|_| Error::ByteCountOverflow)?;
        let total = self
            .total
            .checked_add(count)
            .ok_or(Error::ByteCountOverflow)?;
        if self.first.is_none() {
            for (i, &byte) in bytes.iter().enumerate() {
                while self.partial > 0 && byte != self.pattern[self.partial] {
                    self.partial = self.prefix[self.partial - 1];
                }
                if byte == self.pattern[self.partial] {
                    self.partial += 1;
                }
                if self.partial == self.pattern.len() {
                    // Prechecked chunk endpoint bounds this addition, and a
                    // complete match guarantees the subtraction cannot underflow.
                    self.first = Some(self.total + i as u64 + 1 - self.pattern.len() as u64);
                    self.partial = self.prefix[self.partial - 1];
                    break;
                }
            }
        }
        self.total = total;
        Ok(self.first)
    }
    pub fn matched_offset(&self) -> Option<u64> {
        self.first
    }
    pub fn bytes_seen(&self) -> u64 {
        self.total
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn split_across_chunks() {
        let mut m = Matcher::new(b"ready").unwrap();
        assert_eq!(m.feed(b"xre"), Ok(None));
        assert_eq!(m.feed(b"a"), Ok(None));
        assert_eq!(m.feed(b"dy!"), Ok(Some(1)));
        assert_eq!(m.bytes_seen(), 7);
    }
    #[test]
    fn overlap_and_prefix_fallback() {
        let mut m = Matcher::new(b"ababac").unwrap();
        assert_eq!(m.feed(b"ababab"), Ok(None));
        assert_eq!(m.feed(b"ac"), Ok(Some(2)));
    }
    #[test]
    fn arbitrary_bytes() {
        let mut m = Matcher::new(&[0, 255, 128]).unwrap();
        assert_eq!(m.feed(&[255, 0, 255]), Ok(None));
        assert_eq!(m.feed(&[128]), Ok(Some(1)));
    }
    #[test]
    fn utf8_offsets_are_bytes() {
        let mut m = Matcher::new("好了".as_bytes()).unwrap();
        let bytes = "前好了".as_bytes();
        assert_eq!(m.feed(&bytes[..4]), Ok(None));
        assert_eq!(m.feed(&bytes[4..]), Ok(Some(3)));
    }
    #[test]
    fn large_stream_bounded_state() {
        let mut pattern = vec![b'a'; MAX_PATTERN_BYTES];
        pattern[MAX_PATTERN_BYTES - 1] = b'b';
        let mut m = Matcher::new(&pattern).unwrap();
        let chunk = vec![b'a'; 8192];
        for _ in 0..128 {
            assert_eq!(m.feed(&chunk), Ok(None));
        }
        assert_eq!(m.feed(b"b"), Ok(Some(128 * 8192 - 4095)));
        assert_eq!(m.pattern.len(), MAX_PATTERN_BYTES);
        assert_eq!(m.prefix.len(), MAX_PATTERN_BYTES);
    }
    #[test]
    fn no_match_and_empty_feed() {
        let mut m = Matcher::new(b"z").unwrap();
        assert_eq!(m.feed(b""), Ok(None));
        assert_eq!(m.feed(b"abcdef"), Ok(None));
        assert_eq!(m.bytes_seen(), 6);
        assert_eq!(m.matched_offset(), None);
    }
    #[test]
    fn pattern_bounds() {
        assert_eq!(Matcher::new(b"").unwrap_err(), Error::EmptyPattern);
        assert!(Matcher::new(&vec![0; MAX_PATTERN_BYTES]).is_ok());
        assert_eq!(
            Matcher::new(&vec![0; MAX_PATTERN_BYTES + 1]).unwrap_err(),
            Error::PatternTooLong
        );
    }
    #[test]
    fn first_match_sticky_and_counts_tail() {
        let mut m = Matcher::new(b"aa").unwrap();
        assert_eq!(m.feed(b"baaaa"), Ok(Some(1)));
        assert_eq!(m.feed(b"aa"), Ok(Some(1)));
        assert_eq!(m.feed(b""), Ok(Some(1)));
        assert_eq!(m.matched_offset(), Some(1));
        assert_eq!(m.bytes_seen(), 7);
    }
    #[test]
    fn overflow_is_atomic_even_after_match() {
        let mut m = Matcher::new(b"ab").unwrap();
        m.total = u64::MAX - 1;
        let before = m.clone();
        assert_eq!(m.feed(b"ab"), Err(Error::ByteCountOverflow));
        assert_eq!(
            (m.total, m.partial, m.first),
            (before.total, before.partial, before.first)
        );
        assert_eq!(m.feed(b"a"), Ok(None));
        assert_eq!(m.feed(b"b"), Err(Error::ByteCountOverflow));
        assert_eq!(m.partial, 1);
        let mut m = Matcher::new(b"a").unwrap();
        assert_eq!(m.feed(b"a"), Ok(Some(0)));
        m.total = u64::MAX;
        assert_eq!(m.feed(b"x"), Err(Error::ByteCountOverflow));
        assert_eq!(m.feed(b""), Ok(Some(0)));
    }
    #[test]
    fn every_split_matches_naive_search() {
        let text = b"aabaabaaaabaabac";
        for pattern in [&b"aaba"[..], &b"abac"[..], &b"xxx"[..], &b"a"[..]] {
            let expected = text
                .windows(pattern.len())
                .position(|w| w == pattern)
                .map(|n| n as u64);
            for split in 0..=text.len() {
                let mut m = Matcher::new(pattern).unwrap();
                m.feed(&text[..split]).unwrap();
                assert_eq!(m.feed(&text[split..]), Ok(expected));
            }
        }
    }
}
