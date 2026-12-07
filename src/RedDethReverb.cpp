// Red Deth Reverb - Corpsesoniq
//
// A reverb that will not hold still. Decay is not a knob position here, it is a sixteen-step
// sequence, walked in time with the host. Three bands read that same sequence at different
// offsets, so the lows can still be blooming while the highs have already slammed shut, and
// SPREAD is how far apart they drift. A second sixteen-step lane arms the distortion, so the
// grit lands on the steps you chose and nowhere else.
//
// The circuit is in deth.h. This file is the sequencer and the box around it.

#include "mpc_plugin.h"
#include "deth.h"

#include <algorithm>
#include <atomic>
#include <cstdio>
#include <string>

class RedDethReverb : public mpc::Plugin
{
public:
    // Parameter order is permanent once anyone has a project saved: new ones go on the end.
    enum {
        kOutput = 0, kMix, kSize, kRate, kSpread, kDrive, kTone,
        kRun, kBands, kGrit, kFreeze, kLength,
        kStep1,                                   // 16 decay steps
        kGrit1 = kStep1 + deth::kSteps,           // 16 grit steps
        kPos   = kGrit1 + deth::kSteps,           // playhead, driven by the plugin
        kCutoff, kReso,                           // appended after 1.0.0
        kNumParams
    };

    static mpc::PluginInfo makeInfo()
    {
        mpc::PluginInfo i;
        i.name = "Red Deth Reverb";
        i.vendor = "Corpsesoniq";
        i.uniqueId = MPC_FOURCC('C', 'h', 'c', '6');
        i.version = 1200;
        i.isInstrument = false;
        i.numInputs = 2;
        i.numOutputs = 2;
        i.tailSamples = 440000;          // a long step can ring for ten seconds
        return i;
    }

    RedDethReverb() : mpc::Plugin(makeInfo())
    {
        using namespace mpc;
        // Parameter 0 is nudged by the host on every load, so it is the one that only changes
        // level.
        addParam(floatParam("out",    "Output", 0.0f, 100.0f, 70.0f, "%", 0));
        addParam(floatParam("mix",    "Mix",    0.0f, 100.0f, 50.0f, "%", 0));
        addParam(floatParam("size",   "Size",   0.0f, 100.0f, 55.0f, "%", 0));
        addParam(choiceParam("rate",  "Rate",
                             {"1/1", "1/2", "1/4", "1/4T", "1/8", "1/8T", "1/16", "1/32"}, 4));
        addParam(floatParam("spread", "Spread", 0.0f, 100.0f, 35.0f, "%", 0));
        addParam(floatParam("drive",  "Drive",  0.0f, 100.0f, 45.0f, "%", 0));
        addParam(floatParam("tone",   "Tone",   0.0f, 100.0f, 50.0f, "%", 0));
        addParam(choiceParam("run",   "Run",    {"HOLD", "RUN"}, 1));
        addParam(choiceParam("bands", "Bands",  {"FULL", "SPLIT"}, 1));
        addParam(choiceParam("grit",  "Grit",   {"OFF", "ON"}, 1));
        addParam(choiceParam("frz",   "Freeze", {"OFF", "ON"}, 0));
        addParam(intParam("len",      "Length", 1, 16, 16, ""));

        // The sequence itself. A default that already moves, so the plugin does something the
        // moment it is dropped on a track rather than sitting there sounding like a plate.
        static const float kDefault[deth::kSteps] = {
            82, 18, 46, 18, 64, 18, 34, 92, 24, 58, 18, 40, 76, 18, 30, 55
        };
        for (int i = 0; i < deth::kSteps; ++i)
        {
            char id[8], nm[16];
            std::snprintf(id, sizeof id, "st%d", i + 1);
            std::snprintf(nm, sizeof nm, "Step %d", i + 1);
            addParam(floatParam(id, nm, 0.0f, 100.0f, kDefault[i], "%", 0));
        }
        static const int kGritDefault[deth::kSteps] = { 1,0,0,0, 0,0,1,0, 0,0,0,1, 0,0,1,0 };
        for (int i = 0; i < deth::kSteps; ++i)
        {
            char id[8], nm[16];
            std::snprintf(id, sizeof id, "g%d", i + 1);
            std::snprintf(nm, sizeof nm, "Grit %d", i + 1);
            addParam(choiceParam(id, nm, {"-", "X"}, kGritDefault[i]));
        }
        addParam(intParam("pos", "Pos", 0, 15, 0, ""));
        addParam(floatParam("cut",  "Cutoff", 0.0f, 100.0f, 100.0f, "%", 0));
        addParam(floatParam("reso", "Reso",   0.0f, 100.0f, 15.0f,  "%", 0));

        if (numParams() != kNumParams) mpc::log("Red Deth: parameter count mismatch");
        addPrograms();
    }

    void prepare(double sampleRate, int /*maxBlock*/) override
    {
        sr_ = (float)sampleRate;
        for (int b = 0; b < deth::kBands; ++b) tank_[b].setSampleRate(sr_);
        lo_.clear(); hi_.clear();
        dcL_.setSampleRate(sr_); dcR_.setSampleRate(sr_);
        lo_.set(220.0f, sr_);
        hi_.set(2200.0f, sr_);
        fL_.clear(); fR_.clear();
        lastCut_ = lastReso_ = -1.0f;
        phase_ = 0.0;
        step_ = 0;
        lastPpq_ = -1.0;
        outSm_ = mixSm_ = driveSm_ = 0.0f;
        lastSize_ = -1.0f;
        // 20 ms to walk a feedback gain from one step's value to the next: slow enough that no
        // step boundary clicks, fast enough that a 1/16 at 170 bpm still lands on time.
        ramp_ = 1.0f / (0.020f * sr_);
    }

    bool formatValue(int index, float plainValue, std::string& out) override
    {
        // A step's number means nothing; its decay time in seconds is the thing you are
        // setting, so say that instead.
        if (index == kCutoff)
        {
            char b[32];
            std::snprintf(b, sizeof b, "%.0f Hz", (double)hzFrom(plainValue));
            out = b;
            return true;
        }
        if (index >= kStep1 && index < kStep1 + deth::kSteps)
        {
            char b[32];
            std::snprintf(b, sizeof b, "%.2f s", (double)rt60From(plainValue));
            out = b;
            return true;
        }
        return false;
    }

    void process(mpc::ProcessContext& ctx) override
    {
        const int n = ctx.numFrames;
        if (n <= 0 || ctx.numOutputs < 1) return;

        float* outL = ctx.outputs[0];
        float* outR = ctx.numOutputs > 1 ? ctx.outputs[1] : ctx.outputs[0];
        const float* inL = (ctx.numInputs > 0 && ctx.inputs) ? ctx.inputs[0] : nullptr;
        const float* inR = (ctx.numInputs > 1 && ctx.inputs) ? ctx.inputs[1] : inL;

        // ---- how long a step lasts -------------------------------------------------------
        // Tempo first. The host does not always have one - it is only valid while the sequencer
        // is actually running - so when it is missing the sequence free-runs at 120 rather than
        // stopping dead, which would make the plugin look broken on an idle track.
        const double bpm = (ctx.transport.tempoValid && ctx.transport.bpm > 1.0)
                           ? ctx.transport.bpm : 120.0;
        static const float kBeats[8] = { 4.0f, 2.0f, 1.0f, 2.0f / 3.0f,
                                         0.5f, 1.0f / 3.0f, 0.25f, 0.125f };
        const float beats = kBeats[clampi(getInt(kRate), 0, 7)];
        const double stepSec = beats * 60.0 / bpm;
        const double inc = 1.0 / (stepSec * sr_);

        const int len = clampi(getInt(kLength), 1, deth::kSteps);
        const bool running = get(kRun) >= 0.5f;
        const bool split = get(kBands) >= 0.5f;
        const bool gritOn = get(kGrit) >= 0.5f;
        const bool freeze = get(kFreeze) >= 0.5f;

        // If the host is playing, lock the step to its musical position so the sequence lines
        // up with the bar instead of drifting from wherever the plugin happened to load.
        if (running && ctx.transport.ppqValid && ctx.transport.playing)
        {
            const double inSteps = ctx.transport.ppqPos / beats;
            step_ = ((int)std::floor(inSteps)) % len;
            if (step_ < 0) step_ += len;
            phase_ = inSteps - std::floor(inSteps);
        }

        // ---- per-block control -----------------------------------------------------------
        const float size = get(kSize);
        if (size != lastSize_)
        {
            const float scale = 0.35f + size * 0.013f;        // 0.35x to 1.65x
            for (int b = 0; b < deth::kBands; ++b) tank_[b].setSize(scale * kBandScale[b]);
            lastSize_ = size;
        }
        const float tone = get(kTone) * 0.01f;
        for (int b = 0; b < deth::kBands; ++b)
            tank_[b].setDamp(0.08f + 0.80f * tone * kBandDamp[b]);

        // SPREAD in steps: at zero the three bands read the same step, wound up they are four
        // steps apart and pulling in different directions.
        const int spread = (int)(get(kSpread) * 0.04f + 0.5f);   // 0..4
        for (int b = 0; b < deth::kBands; ++b)
        {
            const int s = ((step_ + b * spread) % len + len) % len;
            tank_[b].setDecay(rt60From(get(kStep1 + s)));
            if (freeze) tank_[b].setFreeze(true);
        }
        // The grit lane is read on the un-offset step, so the distortion lands where you put it
        // regardless of what SPREAD is doing to the bands.
        const bool gritNow = gritOn && get(kGrit1 + step_) >= 0.5f;

        const float cut = get(kCutoff), reso = get(kReso);
        if (cut != lastCut_ || reso != lastReso_)
        {
            const float q = 0.5f + reso * 0.115f;      // 0.5 .. 12
            fL_.set(hzFrom(cut), q, sr_);
            fR_.set(hzFrom(cut), q, sr_);
            lastCut_ = cut; lastReso_ = reso;
        }

        const float outTgt = gainFrom(get(kOutput));
        const float mixTgt = get(kMix) * 0.01f;
        const float drvTgt = gritNow ? (1.0f + get(kDrive) * 0.14f) : 1.0f;
        const float sm = 1.0f - std::exp(-1.0f / (0.004f * sr_));

        // ---- the sample loop -------------------------------------------------------------
        for (int i = 0; i < n; ++i)
        {
            const float dryL = inL ? inL[i] : 0.0f;
            const float dryR = inR ? inR[i] : dryL;
            const float mono = freeze ? 0.0f : (dryL + dryR) * 0.5f;

            outSm_   += (outTgt - outSm_) * sm;
            mixSm_   += (mixTgt - mixSm_) * sm;
            driveSm_ += (drvTgt - driveSm_) * sm;

            float wl = 0.0f, wr = 0.0f;
            if (split)
            {
                float low, rest, mid, high;
                lo_.tick(mono, low, rest);
                hi_.tick(rest, mid, high);
                const float feed[deth::kBands] = { low, mid, high };
                for (int b = 0; b < deth::kBands; ++b)
                {
                    float l, r;
                    tank_[b].tick(feed[b], l, r, ramp_);
                    wl += l; wr += r;
                }
            }
            else
            {
                // FULL: one tank, the whole signal, still sequenced. The lows band is used
                // because its delay lines are the longest.
                float l, r;
                tank_[0].tick(mono, l, r, ramp_);
                wl = l; wr = r;
            }

            // Filter first, grit second: a wound-up resonance should be driving the
            // distortion, not cleaning up after it.
            wl = fL_.tick(wl);
            wr = fR_.tick(wr);

            if (driveSm_ > 1.001f)
            {
                const float mk = 1.0f / driveSm_;     // make-up, or armed steps just get louder
                wl = deth::sat(wl * driveSm_) * (0.6f + 0.4f * mk);
                wr = deth::sat(wr * driveSm_) * (0.6f + 0.4f * mk);
            }

            wl = dcL_.tick(wl);
            wr = dcR_.tick(wr);

            outL[i] = (dryL + (wl - dryL) * mixSm_) * outSm_;
            if (outR != outL) outR[i] = (dryR + (wr - dryR) * mixSm_) * outSm_;
        }

        // ---- advance the sequencer -------------------------------------------------------
        if (running && !(ctx.transport.ppqValid && ctx.transport.playing))
        {
            phase_ += inc * n;
            while (phase_ >= 1.0) { phase_ -= 1.0; step_ = (step_ + 1) % len; }
        }
        if (step_ != lastPos_)
        {
            lastPos_ = step_;
            set(kPos, (float)step_);
            notifyHostParameterChanged(kPos);
        }
    }

private:
    static int clampi(int v, int lo, int hi) { return v < lo ? lo : (v > hi ? hi : v); }

    // A step's 0..100 becomes a decay time. Exponential, because the useful range runs from a
    // gated snap to a cavern and a linear knob would spend most of its travel in the middle.
    static float rt60From(float pct) { return 0.08f * std::pow(150.0f, pct * 0.01f); }

    // 0..100 to a cutoff, exponentially: 60 Hz to 18 kHz, so the knob spends its travel
    // where the ear does.
    static float hzFrom(float pct) { return 60.0f * std::pow(300.0f, pct * 0.01f); }

    // Unity at the default position, about +6 dB above it.
    static float gainFrom(float pct) { const float g = pct * (1.0f / 70.0f); return g * g; }

    void addPrograms()
    {
        auto p = [&](const char* name, float out, float mix, float size, float rate,
                     float spread, float drive, float tone, const char* seq, const char* grit)
        {
            std::vector<float> v{ out, mix, size, rate, spread, drive, tone,
                                  1.0f, 1.0f, 1.0f, 0.0f, 16.0f };
            for (int i = 0; i < deth::kSteps; ++i)
                v.push_back((float)((seq[i] - '0') * 11));          // '0'..'9' -> 0..99
            for (int i = 0; i < deth::kSteps; ++i)
                v.push_back(grit[i] == 'x' ? 1.0f : 0.0f);
            v.push_back(0.0f);        // pos
            v.push_back(100.0f);      // cutoff
            v.push_back(15.0f);       // reso
            addProgram(name, v);
        };
        // Rate index: 0=1/1 1=1/2 2=1/4 3=1/4T 4=1/8 5=1/8T 6=1/16 7=1/32
        //                            out mix size rate spr drv tone  sequence            grit
        p("Red Deth",                  70, 50,  55,  4,  35, 45, 50, "8142613802374915", "x.....x....x..x.");
        p("Gated Tide",                70, 60,  40,  6,   0, 30, 40, "9090909090909090", "x...x...x...x...");
        p("Three Bands Pulling Apart", 68, 65,  62,  4, 100, 35, 55, "7315824069135827", ".x....x....x...x");
        p("Slam Shut",                 72, 45,  30,  7,  20, 70, 25, "9111911191119111", "xx..xx..xx..xx..");
        p("Cathedral Stutter",         66, 70,  85,  3,  50, 20, 70, "9293949596979899", "......x.......x.");
        p("Skeleton Key",              70, 55,  48,  5,  75, 85, 35, "2919391949596979", "x.x.x.x.x.x.x.x.");
        p("The Great Wave",            64, 75,  95,  2,  60, 25, 80, "1234567898765432", "...x........x...");
        p("Hold Still",                70, 40,  55,  4,   0,  0, 50, "5555555555555555", "................");

        // --- for drums -----------------------------------------------------------------
        p("Snare Only",                70, 42,  45,  6,  25, 40, 45, "1191119111911191", "....x.......x...");
        p("Backbeat Bloom",            70, 52,  60,  6,  40, 30, 55, "1118111811181118", "...x.......x....");
        p("Off Grid",                  68, 58,  52,  5,  65, 50, 48, "8151815181518151", ".x...x...x...x..");
        p("Hat Shimmer",               72, 38,  28,  7,  85, 20, 85, "3141314131413141", "................");
        p("Breakbeat Cave",            66, 62,  78,  4,  55, 35, 60, "9222922292229222", "x...............");
        p("Kick Ducked",               70, 48,  50,  6,  30, 55, 40, "1119111911191119", "x.......x.......");
        p("Trash Compactor",           68, 55,  22,  7,  15, 95, 20, "2121212121212121", "xxxxxxxxxxxxxxxx");
        p("Every Fourth",              70, 50,  58,  6,  45, 65, 50, "1112111211121112", "...x...x...x...x");

        // --- longer shapes --------------------------------------------------------------
        p("Tide Going Out",            68, 68,  72,  3,  70, 25, 65, "9876543212345678", "........x.......");
        p("Drowning",                  64, 80,  88,  2,  90, 40, 75, "9999777755553333", ".....x.....x....");
        p("Morse",                     70, 46,  35,  7,  10, 60, 35, "9119911991199119", "x..xx..xx..xx..x");
        p("Thirty Three Six Nine",     68, 60,  65,  5,  80, 45, 55, "3693693693693693", "..x..x..x..x..x.");
        p("Half Light",                70, 55,  55,  4,  50, 30, 50, "7474747474747474", "..x...x...x...x.");
        p("Rust",                      66, 72,  80,  3,  95, 75, 30, "8362947158362947", "x.x..x.x..x.x..x");
        p("One Long Breath",           68, 65,  92,  1,  40, 20, 70, "9999999999999999", "...............x");
        p("Hailstorm",                 72, 44,  18,  7, 100, 80, 15, "1212112121121211", "x.xx.x.xx.x.xx.x");
    }

    float sr_ = 44100.0f;
    deth::Tank tank_[deth::kBands];
    deth::Split lo_, hi_;
    deth::DCBlock dcL_, dcR_;
    deth::Filter fL_, fR_;

    // The low band's lines run longest and damp least; the highs are short and dark, which is
    // how a real space behaves and keeps the three from sounding like one reverb in triplicate.
    static constexpr float kBandScale[deth::kBands] = { 1.30f, 1.00f, 0.72f };
    static constexpr float kBandDamp[deth::kBands]  = { 0.55f, 0.85f, 1.00f };

    double phase_ = 0.0, lastPpq_ = -1.0;
    int step_ = 0, lastPos_ = -1;
    float outSm_ = 0.0f, mixSm_ = 0.0f, driveSm_ = 1.0f;
    float lastSize_ = -1.0f, ramp_ = 0.001f;
    float lastCut_ = -1.0f, lastReso_ = -1.0f;
};

constexpr float RedDethReverb::kBandScale[deth::kBands];
constexpr float RedDethReverb::kBandDamp[deth::kBands];

MPC_PLUGIN_ENTRY(RedDethReverb)
