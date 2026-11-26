"""Well-known Solana token mints. Other tokens can be configured by mint address;
their decimals are read from chain."""

SOL_MINT = "So11111111111111111111111111111111111111112"  # wrapped SOL
USDC_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"

KNOWN_DECIMALS = {SOL_MINT: 9, USDC_MINT: 6}
