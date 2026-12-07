// deth.h - the circuit inside Red Deth Reverb.
//
// A reverb whose decay time is not a setting but a sequence. Sixteen steps, each holding a
// decay; the sequencer walks them in time with the host. Three bands read that same sequence
// at different offsets, so at any instant the lows can still be blooming while the highs have
// already snapped shut. That offset is the whole trick, and it is one knob.
//
//   in -> [ LOW  ] -> FDN (step i+0*spread) -.
//      -> [ MID  ] -> FDN (step i+1*spread) -+-> GRIT (armed steps only) -> out
//      -> [ HIGH ] -> FDN (step i+2*spread) -'
//
// Realtime rules: no allocation, no locks, no transcendental functions per sample. tan() and
// pow() appear once per block at most, never inside a sample loop.

#pragma once

#include <cmath>
#include <cstdint>
#include <cstring>

namespace deth
{

static constexpr float kPi = 3.14159265358979f;
static constexpr int kSteps = 16;
static constexpr int kBands = 3;
static constexpr int kLines = 4;        // delay lines per reverb

// A decaying tail is nothing but a long approach to zero, and on ARM a denormal costs far more
// than a normal multiply. Every state that can ring gets flushed.
inline float undenorm(float x) { return (x > -1e-20f && x < 1e-20f) ? 0.0f : x; }

// Padé tanh: saturation for one divide instead of an exponential.
inline float sat(float x)
{
    if (x < -3.0f) return -1.0f;
    if (x >  3.0f) return  1.0f;
    const float x2 = x * x;
    return x * (27.0f + x2) / (27.0f + 9.0f * x2);
}

// --------------------------------------------------------------------------------------------
// A fixed-capacity delay line. Power-of-two so the wrap is a mask rather than a branch.
template <int CAP>
class Line
{
public:
    void clear() { std::memset(buf_, 0, sizeof buf_); w_ = 0; }
    void setLength(int n) { len_ = n < 1 ? 1 : (n > CAP - 1 ? CAP - 1 : n); }
    int length() const { return len_; }

    float read() const { return buf_[(w_ - len_) & (CAP - 1)]; }
    void write(float v) { buf_[w_] = undenorm(v); w_ = (w_ + 1) & (CAP - 1); }

private:
    float buf_[CAP] = {};
    int w_ = 0, len_ = 1;
};

// A one-pole lowpass, used to damp each delay line so the tail darkens as it decays - which is
// what rooms do, and without it a long decay just sounds like a stuck oscillator.
class Damp
{
public:
    void set(float a) { a_ = a < 0.0f ? 0.0f : (a > 0.99f ? 0.99f : a); }
    void clear() { z_ = 0.0f; }
    float tick(float x) { z_ = undenorm(z_ + (x - z_) * (1.0f - a_)); return z_; }
private:
    float a_ = 0.5f, z_ = 0.0f;
};

// A Schroeder allpass, for smearing the input before it reaches the tank. Without diffusion a
// transient arrives at the delay lines as a transient and the first few milliseconds sound like
// a slapback rather than a room.
template <int CAP>
class Allpass
{
public:
    void clear() { line_.clear(); }
    void set(int n, float g) { line_.setLength(n); g_ = g; }
    float tick(float x)
    {
        const float d = line_.read();
        const float v = x + d * g_;
        line_.write(v);
        return undenorm(d - v * g_);
    }
private:
    Line<CAP> line_;
    float g_ = 0.5f;
};

// --------------------------------------------------------------------------------------------
// One band's reverb: a four-line feedback delay network with a Householder mixing matrix.
//
// Householder because it is maximally diffuse for the arithmetic: the mix is one sum and four
// subtractions, no matrix multiply. Four lines is enough for a dense tail at these decay times
// and cheap enough to run three of them on an MPC.
class Tank
{
public:
    void setSampleRate(float sr)
    {
        sr_ = sr;
        clear();
    }

    void clear()
    {
        for (int i = 0; i < kLines; ++i) { line_[i].clear(); damp_[i].clear(); }
        ap_[0].clear(); ap_[1].clear();
        for (int i = 0; i < kLines; ++i) g_[i] = gTarget_[i] = 0.0f;
    }

    // Per block. base lengths are scaled by size; the ratios are mutually prime-ish so the
    // echoes never line up into a flutter.
    void setSize(float scale)
    {
        static const int kBase[kLines] = { 1237, 1601, 2053, 2399 };
        static const int kAp[2] = { 311, 479 };
        for (int i = 0; i < kLines; ++i)
        {
            int n = (int)(kBase[i] * scale);
            if (n < 64) n = 64;
            line_[i].setLength(n);
        }
        for (int i = 0; i < 2; ++i)
        {
            int n = (int)(kAp[i] * scale);
            if (n < 16) n = 16;
            ap_[i].set(n, 0.62f);
        }
    }

    // rt60 in seconds. The per-line gain that yields it is a pow() per line per block, which is
    // fine at control rate and would not be inside the sample loop.
    void setDecay(float rt60)
    {
        if (rt60 < 0.05f) rt60 = 0.05f;
        for (int i = 0; i < kLines; ++i)
        {
            const float lenSec = (float)line_[i].length() / sr_;
            float g = std::pow(10.0f, -3.0f * lenSec / rt60);
            if (g > 0.9995f) g = 0.9995f;      // short of 1, or it never decays at all
            gTarget_[i] = g;
        }
    }

    void setFreeze(bool on)
    {
        if (!on) return;
        for (int i = 0; i < kLines; ++i) gTarget_[i] = 1.0f;
    }

    void setDamp(float a) { for (int i = 0; i < kLines; ++i) damp_[i].set(a); }

    // Returns the band's stereo contribution. One tank feeds both channels, taking its left
    // from two lines and its right from the other two - far cheaper than two whole tanks and it
    // still comes out wide, because those lines are different lengths.
    void tick(float x, float& outL, float& outR, float ramp)
    {
        float v = ap_[0].tick(x);
        v = ap_[1].tick(v);

        float d[kLines];
        for (int i = 0; i < kLines; ++i) d[i] = line_[i].read();

        // Householder: every line gets the sum of all of them, less twice its own.
        const float s = 0.5f * (d[0] + d[1] + d[2] + d[3]);
        for (int i = 0; i < kLines; ++i)
        {
            // Walk the gain towards its target rather than jumping. A step change in feedback
            // is audible as a click, and this sequencer changes it sixteen times a bar.
            float& g = g_[i];
            if (g < gTarget_[i]) { g += ramp; if (g > gTarget_[i]) g = gTarget_[i]; }
            else if (g > gTarget_[i]) { g -= ramp; if (g < gTarget_[i]) g = gTarget_[i]; }

            const float fb = damp_[i].tick(s - d[i]) * g;
            line_[i].write(v + fb);
        }

        outL = undenorm((d[0] + d[2]) * 0.5f);
        outR = undenorm((d[1] + d[3]) * 0.5f);
    }

private:
    float sr_ = 44100.0f;
    Line<8192> line_[kLines];
    Allpass<1024> ap_[2];
    Damp damp_[kLines];
    float g_[kLines] = {}, gTarget_[kLines] = {};
};

// --------------------------------------------------------------------------------------------
// A two-way splitter built on a topology-preserving SVF, taken at its lowpass and highpass taps
// at once. Cascading two of these gives the three bands. TPT rather than a biquad so the
// crossover can be moved without the state misbehaving.
class Split
{
public:
    void clear() { ic1_ = ic2_ = 0.0f; }

    void set(float fHz, float sr)
    {
        const float nyq = 0.45f * sr;
        if (fHz > nyq) fHz = nyq;
        if (fHz < 20.0f) fHz = 20.0f;
        const float g = std::tan(kPi * fHz / sr);
        const float k = 1.41421356f;           // Butterworth
        a1_ = 1.0f / (1.0f + g * (g + k));
        a2_ = g * a1_;
        a3_ = g * a2_;
        k_ = k;
    }

    void tick(float x, float& lo, float& hi)
    {
        const float v3 = x - ic2_;
        const float v1 = a1_ * ic1_ + a2_ * v3;
        const float v2 = ic2_ + a2_ * ic1_ + a3_ * v3;
        ic1_ = undenorm(2.0f * v1 - ic1_);
        ic2_ = undenorm(2.0f * v2 - ic2_);
        lo = undenorm(v2);
        hi = undenorm(x - k_ * v1 - v2);
    }

private:
    float a1_ = 0.0f, a2_ = 0.0f, a3_ = 0.0f, k_ = 1.414f;
    float ic1_ = 0.0f, ic2_ = 0.0f;
};

// --------------------------------------------------------------------------------------------
// A resonant lowpass on the wet path, sitting ahead of the grit so that a wound-up resonance
// feeds the distortion rather than tidying up after it.
//
// Same TPT state variable as the crossover, but taken at the lowpass tap with k as a free
// resonance control instead of pinned to Butterworth. At high resonance the peak runs well
// above unity, so the output is scaled back by k - without that, turning RESO up is just a
// volume knob with a whistle attached.
class Filter
{
public:
    void clear() { ic1_ = ic2_ = 0.0f; }

    void set(float fHz, float q, float sr)
    {
        const float nyq = 0.45f * sr;
        if (fHz > nyq) fHz = nyq;
        if (fHz < 20.0f) fHz = 20.0f;
        if (q < 0.5f) q = 0.5f;
        const float g = std::tan(kPi * fHz / sr);
        const float k = 1.0f / q;
        a1_ = 1.0f / (1.0f + g * (g + k));
        a2_ = g * a1_;
        a3_ = g * a2_;
        // Hold the resonant peak near unity. Not exact - a touch of lift at high Q is what
        // makes a filter feel alive - but enough that RESO stays usable to the top.
        trim_ = 0.35f + 0.65f * k;
    }

    float tick(float x)
    {
        const float v3 = x - ic2_;
        const float v1 = a1_ * ic1_ + a2_ * v3;
        const float v2 = ic2_ + a2_ * ic1_ + a3_ * v3;
        ic1_ = undenorm(2.0f * v1 - ic1_);
        ic2_ = undenorm(2.0f * v2 - ic2_);
        return undenorm(v2 * trim_);
    }

private:
    float a1_ = 0.0f, a2_ = 0.0f, a3_ = 0.0f, trim_ = 1.0f;
    float ic1_ = 0.0f, ic2_ = 0.0f;
};

// A series resistor and a capacitor to ground, which is all a DC blocker is. The saturator can
// leave an offset behind and a reverb will happily recirculate one for ever.
class DCBlock
{
public:
    void setSampleRate(float sr) { r_ = 1.0f - (2.0f * kPi * 8.0f / sr); clear(); }
    void clear() { x1_ = y1_ = 0.0f; }
    float tick(float x)
    {
        const float y = x - x1_ + r_ * y1_;
        x1_ = x; y1_ = undenorm(y);
        return y1_;
    }
private:
    float r_ = 0.999f, x1_ = 0.0f, y1_ = 0.0f;
};

} // namespace deth
