% Records bids.transformers output for every case in cases.json (see README.md).
addpath(genpath('/home/neuro/bidspm/lib/bids-matlab'));
here = fileparts(mfilename('fullpath'));
data = bids.util.tsvread(fullfile(here, 'events.tsv'));
cases = bids.util.jsondecode(fullfile(here, 'cases.json'));
names = fieldnames(cases);
out = struct();
for i = 1:numel(names)
  try
    out.(names{i}) = bids.transformers(cases.(names{i}), data);
  catch err
    out.(names{i}) = struct('error', err.message);
  end
end
fid = fopen(fullfile(here, 'expected.json'), 'w');
fprintf(fid, '%s\n', jsonencode(out));
fclose(fid);
