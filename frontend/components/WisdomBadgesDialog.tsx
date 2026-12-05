import { useState } from "react";
import { Fragment } from "react";
import {
  Dialog,
  DialogPanel,
  DialogTitle,
  Transition,
  TransitionChild,
} from "@headlessui/react";
import { Consumer, BadgeDetail2 } from "api/@types";
import useWisdomBadgesConsumers from "lib/use-wisdom-badges-consumers";
import Fallback from "components/Fallback";

function NoConsumers() {
  return (
    <p className="font-bold">認定している教育委員会は今のところありません。</p>
  );
}

function Consumers({ consumers }: { consumers: Consumer[] }) {
  // 教員育成指標に紐づいていないバッジでは、API が空の一覧を返す（#4）
  if (consumers.length === 0) return <NoConsumers />;
  return (
    <ul className="pl-8 list-disc text-gray-700">
      {consumers.map((consumer) => {
        return <li key={consumer.consumer_id}>{consumer.name}</li>;
      })}
    </ul>
  );
}

type Props = {
  wisdomBadges: BadgeDetail2;
  open: boolean;
  onClose(): void;
};

function WisdomBadgesDialog({ wisdomBadges, open, onClose }: Props) {
  const [shouldFetch, setShouldFetch] = useState(false);
  const { data: consumers, error: consumersError } = useWisdomBadgesConsumers(
    wisdomBadges.badges_id,
    shouldFetch,
  );
  const handleEnter = () => {
    setShouldFetch(true);
  };
  const handleLeave = () => {
    setShouldFetch(false);
  };
  return (
    <Transition appear show={open} as={Fragment}>
      <Dialog as="div" className="relative z-20" onClose={onClose}>
        <TransitionChild
          as={Fragment}
          enter="ease-out duration-300"
          enterFrom="opacity-0"
          enterTo="opacity-100"
          leave="ease-in duration-200"
          leaveFrom="opacity-100"
          leaveTo="opacity-0"
          beforeEnter={handleEnter}
          afterLeave={handleLeave}
        >
          <div className="fixed inset-0 bg-black/25" />
        </TransitionChild>

        <div className="fixed inset-0 overflow-y-auto">
          <div className="flex min-h-full items-center justify-center p-4">
            <TransitionChild
              as={Fragment}
              enter="ease-out duration-300"
              enterFrom="opacity-0 scale-95"
              enterTo="opacity-100 scale-100"
              leave="ease-in duration-200"
              leaveFrom="opacity-100 scale-100"
              leaveTo="opacity-0 scale-95"
            >
              <DialogPanel className="jumpu-card w-full max-w-xl rounded-xl bg-white p-6 shadow-xl">
                <DialogTitle className="text-lg font-bold text-gray-500 mb-6">
                  このバッジは以下の教育委員会に認定されています
                </DialogTitle>
                <Fallback
                  data={consumers}
                  error={consumersError}
                  pending={
                    <div
                      className="flex justify-center items-center w-full h-48"
                      aria-hidden
                    >
                      <div className="jumpu-spinner">
                        <svg viewBox="24 24 48 48">
                          <circle cx="48" cy="48" r="16" />
                        </svg>
                      </div>
                    </div>
                  }
                  fallback={<NoConsumers />}
                >
                  {(data) => <Consumers consumers={data} />}
                </Fallback>
              </DialogPanel>
            </TransitionChild>
          </div>
        </div>
      </Dialog>
    </Transition>
  );
}

export default WisdomBadgesDialog;
