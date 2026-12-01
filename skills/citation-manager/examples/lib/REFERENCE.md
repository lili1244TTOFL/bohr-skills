# 示例文献库（原 .bib 内容，供参考）

平台只接受 .md/.py/.json/.yaml/.txt，`.bib` 不能进包。
实际调用时用 `--lib <你的 .bib 路径>` 指向包外文件；下面是原示例内容。

## core.bib

```bibtex
@article{smith2018,
  author  = {Smith, J. and Brown, L.},
  title   = {Sleep duration and cognitive performance in adults},
  journal = {Sleep},
  year    = {2018},
  volume  = {41},
  number  = {3},
  pages   = {1--12},
  doi     = {10.1093/sleep/zsy001}
}

@article{smith2018dup,
  author  = {Smith, John and Brown, Lee},
  title   = {Sleep duration and cognitive performance in adults.},
  journal = {Sleep},
  year    = {2018},
  volume  = {41},
  number  = {3},
  pages   = {1-12},
  doi     = {10.1093/sleep/zsy001}
}
```

## sample_refs.bib

```bibtex
@article{arnsten2011,
  author  = {Arnsten, A. F. T.},
  title   = {Catecholamine influences on dorsolateral prefrontal cortical networks},
  journal = {Biological Psychiatry},
  year    = {2011},
  volume  = {69},
  number  = {12},
  pages   = {e89--e99},
  doi     = {10.1016/j.biopsych.2011.01.027}
}

@article{vandongen2003,
  author  = {Van Dongen, H. P. A. and Maislin, G. and Mullington, J. M. and Dinges, D. F.},
  title   = {The cumulative cost of additional wakefulness: dose-response effects on neurobehavioral functions and sleep physiology},
  journal = {Sleep},
  year    = {2003},
  volume  = {26},
  number  = {2},
  pages   = {117--126},
  doi     = {10.1093/sleep/26.2.117}
}

@article{lim2010,
  author  = {Lim, J. and Dinges, D. F.},
  title   = {A meta-analysis of the impact of short-term sleep deprivation on cognitive variables},
  journal = {Psychological Bulletin},
  year    = {2010},
  volume  = {136},
  number  = {3},
  pages   = {375--389},
  doi     = {10.1037/a0018883}
}

@book{rosenberg1965,
  author    = {Rosenberg, M.},
  title     = {Society and the adolescent self-image},
  publisher = {Princeton University Press},
  address   = {Princeton},
  year      = {1965},
  pages     = {1--326}
}

@book{wechsler2008,
  author    = {Wechsler, D.},
  title     = {Wechsler Adult Intelligence Scale},
  publisher = {Pearson},
  address   = {San Antonio},
  year      = {2008},
  edition   = {4}
}

@article{psychopy2019,
  author  = {Peirce, J. and Gray, J. R. and Simpson, S. and MacAskill, M. and Hochenberger, R.},
  title   = {PsychoPy2: experiments in behavior made easy},
  journal = {Behavior Research Methods},
  year    = {2019},
  volume  = {51},
  number  = {1},
  pages   = {195--203},
  doi     = {10.3758/s13428-018-01193-y}
}

@article{zhang2019,
  author  = {Zhang, Q. and Li, W.},
  title   = {Sleep restriction and working memory: a meta-analysis of effect sizes},
  journal = {Sleep Medicine Reviews},
  year    = {2019},
  volume  = {46},
  pages   = {1--12},
  doi     = {10.1016/j.smrv.2019.03.002}
}

@article{slowwave2020,
  author  = {Marshall, L. and Born, J.},
  title   = {Sleep slow oscillations and memory consolidation},
  journal = {Nature Neuroscience},
  year    = {2020},
  volume  = {23},
  number  = {7},
  pages   = {845--856},
  doi     = {10.1038/s41593-020-0651-5}
}

@article{pupil2021,
  author  = {Wang, Y. and Chen, H.},
  title   = {Pupil diameter as an objective marker of vigilance under sleep restriction},
  journal = {Journal of Sleep Research},
  year    = {2021},
  volume  = {30},
  number  = {4},
  pages   = {e13210},
  doi     = {10.1111/jsr.13210}
}

@article{nback2018,
  author  = {Jaeggi, S. M. and Buschkuehl, M. and Perrig, W. J. and Meier, B.},
  title   = {The concurrent validity of the n-back task as a working memory measure},
  journal = {Memory},
  year    = {2018},
  volume  = {18},
  number  = {4},
  pages   = {394--412}
}
```
