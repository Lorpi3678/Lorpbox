// Stili di Lorpbox per dj-claude: un ciclo = una battuta (4 battiti), scritti in Fa minore (4A) e poi spostati.
// orbit(5) segna la cassa intonata: conta come batteria.
const kick = (rhythm, drive, decay, note = 'f1') => `note("${rhythm.replaceAll('x', note)}").s("sine").penv(32).pattack(.001).pdecay(.045).attack(.001).decay(${decay}).sustain(0).release(.02).distort(${drive}).orbit(5)`;
export const STYLES = [
  { name: 'Hard Techno', family: 'Techno', bpm: 155, code: `stack(
    ${kick('x*4', 2.4, 0.26)}.gain(.95),
    note("f1*16").s("sawtooth").lpf(130).decay(.09).sustain(0).gain("[0 .5 .62 .5]*4").shape(.5),
    s("[~ ho]*4").gain(.42).hpf(4000), s("hh:3*16").gain("[.1 .16 .26 .16]*4").hpf(6000).pan(sine.slow(3)),
    s("~ cp ~ cp").gain("<0 .4>").room(.25), s("industrial:4(3,16)").gain(.2).hpf(900).room(.4),
    note("<[f3,ab3,c4](3,8) [f3,ab3,c4](3,8) [db3,f3,ab3](3,8) [eb3,g3,bb3](3,8)>").s("sawtooth").lpf(sine.range(500, 2600).slow(8)).lpq(8).decay(.13).sustain(0).delay(.35).delaytime(.29).delayfeedback(.4).room(.35).gain(.34))` },
  { name: 'Techno', family: 'Techno', bpm: 138, code: `stack(
    ${kick('x*4', 1.1, 0.24)}.gain(.9),
    note("f1*16").s("sine").decay(.1).sustain(0).gain("[0 .45 .55 .45]*4").shape(.4),
    s("[~ ho]*4").gain(.32).hpf(5000), s("hh:3*16").gain("[.08 .14 .2 .14]*4").hpf(7000), s("~ cp ~ cp").gain(.3).room(.3),
    note("f3(5,16,<0 0 2 0>)").s("square").lpf(sine.range(300, 1900).slow(16)).lpq(10).decay(.12).sustain(0).delay(.4).delaytime(.326).delayfeedback(.5).gain(.28))` },
  { name: 'Acid', family: 'Techno', bpm: 140, code: `stack(
    ${kick('x*4', 1.5, 0.22)}.gain(.9),
    s("[~ ho]*4").gain(.32).hpf(5000), s("hh:3*8").gain(.14).hpf(7000), s("~ cp ~ cp").gain(.34).room(.2),
    note("<[f2 f2 f3 f2 ab2 f2 eb3 f2 f2 c3 f2 f3 f2 ab2 eb2 f2] [f2 f3 f2 f2 c3 f2 db3 f2 f2 f2 ab2 f2 eb3 f2 c2 eb2]>").s("sawtooth").lpf(sine.range(280, 2800).slow(8)).lpq(16).decay(.11).sustain(.05).distort(.9).gain(.42))` },
  { name: 'Tekno e Tribe', family: 'Techno', bpm: 180, code: `stack(
    ${kick('x*4', 2, 0.2)}.gain(.95),
    note("[~ f2 f2 f2]*4").s("sawtooth").lpf(420).decay(.07).sustain(0).distort(.7).gain(.5),
    s("[~ ho]*4").gain(.34).hpf(5000), s("hh:3*16").gain("[.08 .16 .12 .16]*4").hpf(7000), s("~ ~ ~ [~ cp]").gain(.35),
    note("<f3 [f3 ab3] db4 [c4 eb4]>(7,16)").s("square").lpf(sine.range(500, 3200).slow(8)).lpq(12).decay(.08).sustain(0).delay(.3).delaytime(.25).gain(.28))` },
  { name: 'Hardstyle', family: 'Hard Dance', bpm: 150, code: `stack(
    ${kick('x*4', 2.8, 0.34)}.gain(.95),
    note("[~ <f2 f2 db2 eb2>]*4").s("sawtooth").lpf(520).decay(.16).sustain(.2).distort(1).gain(.5),
    s("[~ ho]*4").gain(.3).hpf(5000), s("~ cp ~ cp").gain(.42).room(.2), s("hh:3*8").gain(.12).hpf(7000),
    note("<[f4 ~ ab4 c5 ~ ab4 g4 ~] [f4 ~ ab4 c5 ~ eb5 db5 c5] [db5 ~ c5 ab4 ~ f4 ab4 ~] [eb5 ~ db5 c5 ~ bb4 g4 ~]>").s("supersaw").lpf(7000).attack(.005).decay(.2).sustain(.5).release(.12).room(.5).delay(.3).delaytime(.3).gain(.62),
    note("<[f3,ab3,c4] [f3,ab3,c4] [db3,f3,ab3] [eb3,g3,bb3]>").s("supersaw").lpf(2600).attack(.02).release(.1).room(.4).gain(.4))` },
  { name: 'Rawstyle', family: 'Hard Dance', bpm: 155, code: `stack(
    ${kick('x*4', 3.6, 0.36)}.gain(.95),
    note("[~ [f1 f2]]*4").s("square").lpf(900).decay(.12).sustain(0).distort(2.4).gain(.34),
    s("[~ ho]*4").gain(.3).hpf(5000), s("~ cp ~ cp").gain(.42).room(.15), s("hoover:2").gain("<.22 0 0 0>").room(.4),
    note("<[f3 f3 ~ f3 gb3 ~ f3 ~] [f3 f3 ~ ab3 gb3 ~ eb3 ~] [f3 f3 ~ f3 gb3 ~ f3 ~] [db4 ~ c4 ~ gb3 ~ eb3 ~]>").s("supersaw").lpf(sine.range(1200, 6000).slow(8)).decay(.14).sustain(.2).distort(1.1).room(.35).gain(.44))` },
  { name: 'Frenchcore', family: 'Hard Dance', bpm: 200, code: `stack(
    ${kick('x*4', 3.2, 0.19)}.gain(.95),
    note("[~ <f2 f2 ab2 eb2>]*4").s("sawtooth").lpf(700).decay(.1).sustain(.1).distort(1.4).gain(.5),
    s("[~ ho]*4").gain(.3).hpf(5000), s("~ cp ~ cp").gain(.36).room(.15),
    note("<[f4 c4 ab4 c4 f5 c5 ab4 c5]!2 [db4 ab4 f4 ab4 db5 ab4 f4 ab4] [eb4 bb4 g4 bb4 eb5 bb4 g4 bb4]>").s("supersaw").lpf(6500).decay(.1).sustain(.25).release(.05).room(.45).delay(.25).delaytime(.225).gain(.55))` },
  { name: 'Uptempo', family: 'Hard Dance', bpm: 210, code: `stack(
    ${kick('<[x*4] [x*4] [x*4] [x x x x*3]>', 4.4, 0.2)}.gain(.95),
    s("[~ ho]*4").gain(.26).hpf(5000), s("~ cp ~ cp").gain(.36), s("hoover:3").gain("<.25 0>").room(.3),
    note("<f3 f3 gb3 eb3>(5,8)").s("square").lpf(1800).decay(.09).sustain(0).distort(2).gain(.3))` },
  { name: 'Happy Hardcore e J-Core', family: 'Hard Dance', bpm: 175, code: `stack(
    ${kick('x*4', 1.8, 0.2)}.gain(.92),
    note("[~ <f2 db2 ab2 eb2>]*4").s("sawtooth").lpf(620).decay(.12).sustain(.1).gain(.5),
    s("amencutup:<0 4 8 2>*8").speed(1.3).hpf(500).gain(.3), s("[~ ho]*4").gain(.28).hpf(5000), s("~ cp ~ cp").gain(.36),
    note("<[f4,ab4,c5](3,8) [db4,f4,ab4](3,8) [ab4,c5,eb5](3,8) [eb4,g4,bb4](3,8)>").s("triangle").decay(.18).sustain(.1).shape(.4).room(.3).gain(.5),
    note("<[c5 ab4 f5 eb5 c5 ab4 bb4 c5] [db5 c5 ab4 f4 ab4 c5 db5 eb5] [eb5 c5 ab5 g5 eb5 c5 bb4 ab4] [bb4 g4 eb5 db5 bb4 g4 ab4 bb4]>").s("supersaw").lpf(8000).decay(.1).sustain(.3).room(.4).delay(.2).delaytime(.257).gain(.42))` },
  { name: 'House', family: 'House', bpm: 125, code: `stack(
    ${kick('x*4', 0.5, 0.26)}.gain(.85),
    s("[~ ho]*4").gain(.36).hpf(4500), s("~ cp ~ cp").gain(.42).room(.2), s("hh:3*16").gain("[.06 .12 .18 .12]*4").hpf(7000),
    note("<[~ f2 ~ f2 ~ ~ ab2 ~] [~ f2 ~ f2 ~ c2 eb2 ~] [~ db2 ~ db2 ~ ~ f2 ~] [~ eb2 ~ eb2 ~ g2 bb2 ~]>").s("sawtooth").lpf(600).decay(.16).sustain(.2).shape(.2).gain(.55),
    note("<[f3,ab3,c4,eb4](3,8,1) [f3,ab3,c4,eb4](3,8,1) [db3,f3,ab3,c4](3,8,1) [eb3,g3,bb3,db4](3,8,1)>").s("sawtooth").lpf(sine.range(900, 2600).slow(8)).decay(.14).sustain(.05).room(.4).delay(.25).delaytime(.36).gain(.3))` },
  { name: 'Tech House', family: 'House', bpm: 128, code: `stack(
    ${kick('x*4', 0.7, 0.24)}.gain(.88),
    s("[~ ho]*4").gain(.34).hpf(5000), s("~ cp ~ cp").gain(.42), s("hh:3*16").gain("[.05 .14 .08 .16]*4").hpf(7000), s("perc:2(5,16,2)").gain(.24).hpf(600), s("tabla:4(3,16,6)").gain(.2),
    note("<[f2 ~ ~ f2 ~ f2 ~ ~ ab2 ~ f2 ~ ~ c2 eb2 ~] [f2 ~ ~ f2 ~ f2 ~ ~ f2 ~ eb2 ~ c2 ~ eb2 ~]>").s("square").lpf(420).decay(.12).sustain(.1).shape(.3).gain(.55),
    note("<f4 ~ ~ [~ eb4]>(3,16,3)").s("square").lpf(1500).decay(.07).sustain(0).delay(.45).delaytime(.35).delayfeedback(.5).room(.3).gain(.22))` },
  { name: 'Afro House', family: 'House', bpm: 122, code: `stack(
    ${kick('x*4', 0.4, 0.28)}.gain(.82),
    s("tabla:<4 6>(5,16,3)").gain(.32).room(.2), s("tabla2:8(7,16,1)").gain(.22).pan(.7), s("perc:1(3,8,2)").gain(.24).room(.3), s("hh:3*8").gain("[.08 .2]*4").hpf(6500), s("~ ~ ~ cp").gain(.25).room(.4),
    note("<f2 f2 db2 eb2>(3,8,1)").s("sine").shape(.4).decay(.25).sustain(.2).gain(.6),
    note("<[f4 ~ c4 eb4 ~ c4 ab3 ~] [~ ab4 ~ g4 eb4 ~ c4 ~]>").s("triangle").decay(.2).sustain(.05).room(.6).delay(.4).delaytime(.37).delayfeedback(.5).gain(.4))` },
  { name: 'Trance', family: 'Trance', bpm: 138, code: `stack(
    ${kick('x*4', 0.9, 0.22)}.gain(.88),
    note("[~ <f2 f2 db2 eb2>!3]*4").s("sawtooth").lpf(520).decay(.08).sustain(.05).gain(.55),
    s("[~ ho]*4").gain(.34).hpf(5000), s("~ cp ~ cp").gain(.38).room(.25),
    note("<[f4 c5 ab4 f5 c5 ab4 eb5 c5]*2 [f4 c5 ab4 f5 c5 ab4 g5 c5]*2 [db4 ab4 f4 db5 ab4 f4 c5 ab4]*2 [eb4 bb4 g4 eb5 bb4 g4 db5 bb4]*2>").s("supersaw").lpf(sine.range(1500, 7000).slow(16)).decay(.09).sustain(.2).room(.5).delay(.35).delaytime(.326).delayfeedback(.45).gain(.45),
    note("<[f3,ab3,c4] [f3,ab3,c4] [db3,f3,ab3] [eb3,g3,bb3]>").s("supersaw").lpf(1800).attack(.05).release(.2).room(.6).gain(.34))` },
  { name: 'Drum & Bass', family: 'Bass e UK', bpm: 174, code: `stack(
    s("[bd:4 ~ ~ ~ ~ bd:4 ~ ~]").gain(.95).shape(.3), s("[~ ~ sn:4 ~ ~ ~ sn:4 ~]").gain(.7).room(.1), s("hh:3*8").gain("[.14 .26]*4").hpf(6500), s("amencutup:<0 2 5 9>*8").hpf(900).gain(.22),
    note("<[f1 ~ ~ f1 ~ ~ ab1 ~] [f1 ~ c2 ~ ~ eb1 ~ ~]>").s("sawtooth").lpf(sine.range(180, 900).slow(2)).distort(1).decay(.3).sustain(.6).gain(.5),
    note("<[f3,ab3,c4] [db3,f3,ab3]>").s("supersaw").lpf(1400).attack(.05).release(.3).room(.6).gain(.32))` },
  { name: 'Dubstep', family: 'Bass e UK', bpm: 140, code: `stack(
    s("bd:4 ~ ~ [~ bd:4]").gain(.95).shape(.3), s("~ ~ sn:4 ~").gain(.8).room(.2), s("hh:3*8").gain("[.1 .22 .14 .22]*2").hpf(6500),
    note("<f1 f1 ab1 eb1>").s("sawtooth").lpf(perlin.range(160, 1600).fast(4)).lpq(9).distort(1.8).sustain(.9).gain(.42),
    note("<[~ f4 ~ ab4 ~ c5 ~ ~] ~>").s("square").lpf(3000).decay(.1).sustain(0).delay(.4).delaytime(.32).room(.4).gain(.26))` },
  { name: 'Reggaeton', family: 'Urban e Latin', bpm: 95, code: `stack(
    s("bd:4*4").gain(.9).shape(.2), s("[~ ~ ~ sn:4 ~ ~ sn:4 ~]*2").gain(.55), s("hh:3*8").gain("[.1 .2]*4").hpf(6500), s("perc:1(3,16,5)").gain(.2),
    note("<[f2 ~ ~ f2 ~ ~ f2 ~] [db2 ~ ~ db2 ~ ~ db2 ~] [ab1 ~ ~ ab1 ~ ~ ab1 ~] [eb2 ~ ~ eb2 ~ ~ eb2 ~]>").s("sine").shape(.4).decay(.3).sustain(.3).gain(.65),
    note("<[f4,ab4,c5] [db4,f4,ab4] [c4,eb4,ab4] [bb3,eb4,g4]>(3,8)").s("triangle").decay(.22).sustain(.05).room(.4).gain(.38))` },
  { name: 'Hyperflip', family: 'Internet e Giappone', bpm: 165, code: `stack(
    s("bd:4(5,16)").gain(.92).shape(.4), s("~ sn:4 ~ sn:4").gain(.65), s("hh:3*16").gain("[.1 .2 .14 .24]*4").hpf(6500), s("amencutup:<0 3 6 1 9 4>*8").speed("<1 1.5>").hpf(600).gain(.3),
    note("<f1 db2 ab1 eb2>(5,16)").s("sawtooth").lpf(700).distort(1.2).decay(.16).sustain(.2).gain(.48),
    note("<[f4,ab4,c5](5,16) [db4,f4,ab4](5,16) [ab4,c5,eb5](5,16) [eb4,g4,bb4](5,16)>").s("supersaw").lpf(9000).decay(.1).sustain(.2).gain(.55),
    note("<[c6 ab5 f5 ab5]*4 [db6 ab5 f5 ab5]*4 [eb6 c6 ab5 c6]*4 [bb5 g5 eb5 g5]*4>").s("square").crush(7).lpf(6000).decay(.05).sustain(0).gain(.14))` },
];
